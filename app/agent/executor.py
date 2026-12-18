"""Bounded explicit-plan executor using existing task, tool, checkpoint, and verification APIs."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from app.execution_identity import idempotency_key, operation_id
from app.persistence import EventStore
from app.tasks import (
    CheckpointClaimError,
    CheckpointRecord,
    CheckpointStore,
    TaskRepository,
    TaskStatus,
)
from app.tools import ToolCallRequest, ToolRegistry, ToolStatus
from app.verification import VerificationEngine, VerificationResult, VerificationStatus

from .contracts import (
    AgentBudgets,
    AgentError,
    AgentErrorCode,
    AgentRunResult,
    BudgetUsage,
    ExecutionPlan,
    PlanStep,
    StepExecutionRecord,
    build_checkpoint_record,
)
from .control import ControlToken, OwnershipLease
from .planner import StructuredPlanner
from .policy import ExecutionPolicy, ExecutionPolicyEvaluator


class OwnershipError(RuntimeError):
    """The task checkpoint is owned by a different active executor."""


class BoundedExecutor:
    def __init__(
        self,
        repository: TaskRepository,
        checkpoints: CheckpointStore,
        events: EventStore,
        registry: ToolRegistry,
        verifier: VerificationEngine,
        *,
        budgets: AgentBudgets | None = None,
        policy: ExecutionPolicy | None = None,
    ) -> None:
        self.repository = repository
        self.checkpoints = checkpoints
        self.events = events
        self.registry = registry
        self.verifier = verifier
        self.budgets = budgets or AgentBudgets()
        self.policy = policy or ExecutionPolicy()
        self.planner = StructuredPlanner()
        self.policy_evaluator = ExecutionPolicyEvaluator()

    async def execute(
        self,
        task_id: str,
        plan: ExecutionPlan,
        *,
        control: ControlToken | None = None,
        approval_granted: bool = False,
        ownership: OwnershipLease | None = None,
    ) -> AgentRunResult:
        task = self.repository.get(task_id)
        control = control or ControlToken()
        ownership = ownership or OwnershipLease.create()
        usage = BudgetUsage()
        started = time.monotonic()
        final_results: list[VerificationResult] = []
        try:
            self.planner.validate(
                plan, task_id=task_id, registry=self.registry, budgets=self.budgets
            )
            decision = self.policy_evaluator.check_plan(plan, self.registry, self.policy)
            if not decision.allowed:
                return await self._fail(
                    task_id,
                    decision.error or _error(AgentErrorCode.INVALID_PLAN, "plan denied"),
                    usage,
                )
            approval_required = self.policy.require_plan_approval and not plan.approved
            if task.status is TaskStatus.CREATED:
                if approval_required and not approval_granted:
                    task = self.repository.transition(
                        task_id, TaskStatus.ANALYZING, expected_version=task.version
                    )
                    task = self.repository.transition(
                        task_id, TaskStatus.PLANNING, expected_version=task.version
                    )
                    task = self.repository.update_plan(
                        task_id, plan.model_dump(mode="json"), expected_version=task.version
                    )
                    task = self.repository.transition(
                        task_id, TaskStatus.AWAITING_APPROVAL, expected_version=task.version
                    )
                    return AgentRunResult(
                        task_id=task_id,
                        status=task.status,
                        succeeded=False,
                        error=_error(
                            AgentErrorCode.APPROVAL_REQUIRED,
                            "plan approval is required",
                        ),
                        plan_id=plan.plan_id,
                    )
            elif task.status is TaskStatus.AWAITING_APPROVAL:
                if not approval_granted:
                    return AgentRunResult(
                        task_id=task_id,
                        status=task.status,
                        succeeded=False,
                        error=_error(
                            AgentErrorCode.APPROVAL_REQUIRED,
                            "plan approval is required",
                        ),
                        plan_id=plan.plan_id,
                    )
                task = self.repository.transition(
                    task_id, TaskStatus.READY, expected_version=task.version
                )
            if task.status is TaskStatus.CREATED:
                task = self.repository.transition(
                    task_id, TaskStatus.ANALYZING, expected_version=task.version
                )
                task = self.repository.transition(
                    task_id, TaskStatus.PLANNING, expected_version=task.version
                )
                task = self.repository.update_plan(
                    task_id, plan.model_dump(mode="json"), expected_version=task.version
                )
                task = self.repository.transition(
                    task_id, TaskStatus.READY, expected_version=task.version
                )
            elif task.status is TaskStatus.PAUSED:
                task = self.repository.transition(
                    task_id, TaskStatus.READY, expected_version=task.version
                )
            if task.status is not TaskStatus.READY:
                return await self._fail(
                    task_id,
                    _error(AgentErrorCode.INVALID_STATE, f"task is {task.status.value}"),
                    usage,
                )
            checkpoint = self._claim_checkpoint(task_id, plan, ownership)
            task = self.repository.transition(
                task_id,
                TaskStatus.RUNNING,
                expected_version=self.repository.get(task_id).version,
            )

            results: dict[str, StepExecutionRecord] = {}
            while checkpoint.pending_step_ids:
                self._assert_ownership(checkpoint, ownership)
                self._check_wall(started)
                if control.cancel_requested:
                    return await self._stop(
                        task_id,
                        TaskStatus.CANCELLED,
                        _error(AgentErrorCode.CANCELLED, "execution cancelled"),
                        usage,
                        ownership,
                    )
                if control.pause_requested:
                    return await self._pause(task_id, usage, ownership, checkpoint)
                if usage.steps_executed >= self.budgets.max_steps:
                    return await self._fail(
                        task_id,
                        _error(AgentErrorCode.BUDGET_EXCEEDED, "step budget exceeded"),
                        usage,
                    )
                if usage.tool_calls >= self.budgets.max_tool_calls:
                    return await self._fail(
                        task_id,
                        _error(AgentErrorCode.BUDGET_EXCEEDED, "tool-call budget exceeded"),
                        usage,
                    )
                step = self._next_ready(
                    plan, checkpoint.completed_operation_ids, checkpoint.pending_step_ids
                )
                if step is None:
                    return await self._fail(
                        task_id,
                        _error(AgentErrorCode.INVALID_DAG, "no executable pending step"),
                        usage,
                    )
                key = idempotency_key(task_id, plan.plan_id, step.step_id, step.arguments)
                attempt = self._attempt_number(task_id, key)
                op_id = operation_id(task_id, plan.plan_id, step.step_id, attempt)
                if self._successful_step(task_id, key, checkpoint):
                    replayed_output = checkpoint.completed_outputs.get(step.step_id, {})
                    checkpoint = self._complete_checkpoint(
                        checkpoint, step, op_id, key, replayed_output, ownership
                    )
                    continue
                self.events.append_event(
                    event_type="task.step_started",
                    task_id=task_id,
                    payload={
                        "step_id": step.step_id,
                        "operation_id": op_id,
                        "idempotency_key": key,
                    },
                )
                checkpoint = self.checkpoints.save_owned(
                    build_checkpoint_record(
                        task_id=task_id,
                        last_completed_step_id=checkpoint.last_completed_step_id,
                        pending_step_ids=checkpoint.pending_step_ids,
                        active_step_id=step.step_id,
                        active_step_repeatable=step.repeatable,
                        completed_outputs=checkpoint.completed_outputs,
                        recovery_notes=checkpoint.recovery_notes,
                        operation_id=op_id,
                        idempotency_key=key,
                        completed_operation_ids=checkpoint.completed_operation_ids,
                        completed_idempotency_keys=checkpoint.completed_idempotency_keys,
                        budget_usage=usage.model_dump(mode="json"),
                    ),
                    owner_id=ownership.owner_id,
                    lease_id=ownership.lease_id,
                    lease_expires_at=ownership.refreshed().expires_at,
                )
                usage.steps_executed += 1
                usage.tool_calls += 1
                request = ToolCallRequest(
                    tool_name=step.tool_name,
                    tool_version=step.tool_version,
                    arguments=step.arguments,
                    task_id=task_id,
                    operation_id=op_id,
                    idempotency_key=key,
                )
                tool_result = await asyncio.to_thread(self.registry.invoke, request)
                checkpoint = self.checkpoints.load(task_id)
                self._assert_ownership(checkpoint, ownership)
                record = StepExecutionRecord(
                    step_id=step.step_id,
                    tool_name=step.tool_name,
                    operation_id=op_id,
                    idempotency_key=key,
                    attempts=attempt,
                    tool_status=tool_result.status,
                    tool_result=tool_result.result,
                    tool_error=tool_result.error,
                    audit_event_id=tool_result.audit_event_id,
                    succeeded=tool_result.status is ToolStatus.SUCCEEDED,
                )
                interrupted = control.cancel_requested or control.pause_requested
                if not tool_result.succeeded:
                    self.events.append_event(
                        event_type="task.step_failed",
                        task_id=task_id,
                        payload={
                            "step_id": step.step_id,
                            "operation_id": op_id,
                            "idempotency_key": key,
                        },
                    )
                    if interrupted:
                        # The caller interrupted while the synchronous handler
                        # was running. The failed attempt is already recorded
                        # above; stop closed instead of failing the task.
                        if control.cancel_requested:
                            return await self._stop(
                                task_id,
                                TaskStatus.CANCELLED,
                                _error(AgentErrorCode.CANCELLED, "execution cancelled"),
                                usage,
                                ownership,
                            )
                        return await self._pause(task_id, usage, ownership)
                    return await self._fail(
                        task_id,
                        _error(AgentErrorCode.STEP_FAILED, "tool step failed", step.step_id),
                        usage,
                        results | {step.step_id: record},
                    )
                if step.verification_rules:
                    usage.verification_calls += 1
                    verification = await asyncio.to_thread(
                        self.verifier.verify_all,
                        step.verification_rules,
                        inputs=tool_result.result or {},
                        task_id=task_id,
                    )
                    record.verification_results = verification
                    if any(item.status is not VerificationStatus.PASS for item in verification):
                        return await self._fail(
                            task_id,
                            _error(
                                AgentErrorCode.VERIFICATION_FAILED,
                                "step verification failed",
                                step.step_id,
                            ),
                            usage,
                            results | {step.step_id: record},
                        )
                results[step.step_id] = record
                self.events.append_event(
                    event_type="task.step_completed",
                    task_id=task_id,
                    payload={
                        "step_id": step.step_id,
                        "operation_id": op_id,
                        "idempotency_key": key,
                        "audit_event_id": tool_result.audit_event_id,
                    },
                )
                checkpoint = self._complete_checkpoint(
                    checkpoint, step, op_id, key, tool_result.result or {}, ownership
                )
                checkpoint = self.checkpoints.save_owned(
                    checkpoint,
                    owner_id=ownership.owner_id,
                    lease_id=ownership.lease_id,
                    lease_expires_at=ownership.refreshed().expires_at,
                )
                if interrupted:
                    # Cancel/pause is honored at the earliest safe boundary: the
                    # step outcome is durably recorded (so nothing is silently
                    # lost or repeated), then no further step is started.
                    if control.cancel_requested:
                        return await self._stop(
                            task_id,
                            TaskStatus.CANCELLED,
                            _error(AgentErrorCode.CANCELLED, "execution cancelled"),
                            usage,
                            ownership,
                        )
                    return await self._pause(task_id, usage, ownership, checkpoint)
            task = self.repository.transition(
                task_id, TaskStatus.VERIFYING, expected_version=self.repository.get(task_id).version
            )
            if plan.final_verification:
                if usage.verification_calls >= self.budgets.max_verification_calls:
                    return await self._fail(
                        task_id,
                        _error(AgentErrorCode.BUDGET_EXCEEDED, "verification-call budget exceeded"),
                        usage,
                    )
                usage.verification_calls += 1
                final_results = await asyncio.to_thread(
                    self.verifier.verify_all,
                    plan.final_verification,
                    inputs={"steps": {key: value.tool_result for key, value in results.items()}},
                    task_id=task_id,
                )
                if any(item.status is not VerificationStatus.PASS for item in final_results):
                    return await self._fail(
                        task_id,
                        _error(AgentErrorCode.VERIFICATION_FAILED, "final verification failed"),
                        usage,
                        results,
                    )
            elif self.policy.require_final_verification:
                return await self._fail(
                    task_id,
                    _error(AgentErrorCode.VERIFICATION_FAILED, "final verification is required"),
                    usage,
                    results,
                )
            task = self.repository.transition(
                task_id, TaskStatus.COMPLETED, expected_version=task.version
            )
            checkpoint = self.checkpoints.save_owned(
                checkpoint.model_copy(update={"budget_usage": usage.model_dump(mode="json")}),
                owner_id=ownership.owner_id,
                lease_id=ownership.lease_id,
                lease_expires_at=ownership.refreshed().expires_at,
            )
            usage.elapsed_seconds = time.monotonic() - started
            return AgentRunResult(
                task_id=task_id,
                status=task.status,
                succeeded=True,
                plan_id=plan.plan_id,
                completed_step_ids=list(results),
                step_results=results,
                budget_usage=usage,
                checkpoint_id=checkpoint.checkpoint_id,
                final_verification_results=final_results,
            )
        except (OwnershipError, CheckpointClaimError) as exc:
            return AgentRunResult(
                task_id=task_id,
                status=self.repository.get(task_id).status,
                succeeded=False,
                error=_error(AgentErrorCode.OWNERSHIP_ERROR, str(exc)),
                budget_usage=usage,
            )
        except Exception as exc:
            return await self._fail(
                task_id, _error(AgentErrorCode.INTERNAL_ERROR, type(exc).__name__), usage
            )

    def _claim_checkpoint(
        self, task_id: str, plan: ExecutionPlan, ownership: OwnershipLease
    ) -> CheckpointRecord:
        initial = CheckpointRecord(
            task_id=task_id,
            pending_step_ids=[step.step_id for step in plan.steps],
        )
        try:
            return self.checkpoints.claim(
                initial,
                owner_id=ownership.owner_id,
                lease_id=ownership.lease_id,
                lease_expires_at=ownership.expires_at,
            )
        except CheckpointClaimError as exc:
            raise OwnershipError(str(exc)) from exc

    @staticmethod
    def _assert_ownership(checkpoint: CheckpointRecord, ownership: OwnershipLease) -> None:
        if checkpoint.owner_id != ownership.owner_id or checkpoint.lease_id != ownership.lease_id:
            raise OwnershipError("executor no longer owns task checkpoint")
        if checkpoint.lease_expires_at is None or checkpoint.lease_expires_at <= datetime.now(UTC):
            raise OwnershipError("task ownership lease expired")

    def _next_ready(
        self, plan: ExecutionPlan, completed: Mapping[str, str], pending: list[str]
    ) -> PlanStep | None:
        for step in plan.steps:
            if step.step_id in pending and all(
                dependency in completed for dependency in step.depends_on
            ):
                return step
        return None

    def _complete_checkpoint(
        self,
        checkpoint: CheckpointRecord,
        step: PlanStep,
        op_id: str,
        key: str,
        output: Any,
        ownership: OwnershipLease,
    ) -> CheckpointRecord:
        completed = dict(checkpoint.completed_outputs)
        completed[step.step_id] = output
        operation_ids = dict(checkpoint.completed_operation_ids)
        operation_ids[step.step_id] = op_id
        keys = dict(checkpoint.completed_idempotency_keys)
        keys[step.step_id] = key
        pending = [item for item in checkpoint.pending_step_ids if item != step.step_id]
        return self.checkpoints.save_owned(
            checkpoint.model_copy(
                update={
                    "active_step_id": None,
                    "active_operation_id": None,
                    "active_idempotency_key": None,
                    "last_completed_step_id": step.step_id,
                    "pending_step_ids": pending,
                    "completed_outputs": completed,
                    "completed_operation_ids": operation_ids,
                    "completed_idempotency_keys": keys,
                }
            ),
            owner_id=ownership.owner_id,
            lease_id=ownership.lease_id,
            lease_expires_at=ownership.refreshed().expires_at,
        )

    def _successful_step(self, task_id: str, key: str, checkpoint: CheckpointRecord) -> bool:
        return key in checkpoint.completed_idempotency_keys.values() or any(
            event.event_type == "task.step_completed"
            and event.task_id == task_id
            and event.payload.get("idempotency_key") == key
            for event in self.events.iter_records()
        )

    def _attempt_number(self, task_id: str, key: str) -> int:
        return 1 + sum(
            1
            for event in self.events.for_task(task_id)
            if event.payload.get("idempotency_key") == key
            and event.event_type == "task.step_started"
        )

    def _check_wall(self, started: float) -> None:
        if time.monotonic() - started >= self.budgets.max_wall_time_seconds:
            raise TimeoutError("agent wall-clock budget exceeded")

    async def _pause(
        self,
        task_id: str,
        usage: BudgetUsage,
        ownership: OwnershipLease,
        checkpoint: CheckpointRecord | None = None,
    ) -> AgentRunResult:
        paused = self.repository.get(task_id)
        if paused.status is TaskStatus.RUNNING:
            paused = self.repository.transition(
                task_id,
                TaskStatus.PAUSED,
                expected_version=paused.version,
                reason="pause requested",
            )
        checkpoint_id = checkpoint.checkpoint_id if checkpoint is not None else None
        if self.checkpoints.exists(task_id):
            stored = self.checkpoints.load(task_id)
            checkpoint_id = checkpoint_id or stored.checkpoint_id
            self.checkpoints.save_owned(
                stored.model_copy(update={"budget_usage": usage.model_dump(mode="json")}),
                owner_id=ownership.owner_id,
                lease_id=ownership.lease_id,
                lease_expires_at=ownership.refreshed().expires_at,
            )
        return AgentRunResult(
            task_id=task_id,
            status=paused.status,
            succeeded=False,
            error=_error(AgentErrorCode.PAUSED, "execution paused"),
            budget_usage=usage,
            checkpoint_id=checkpoint_id,
        )

    async def _stop(
        self,
        task_id: str,
        status: TaskStatus,
        error: AgentError,
        usage: BudgetUsage,
        ownership: OwnershipLease,
    ) -> AgentRunResult:
        if self.checkpoints.exists(task_id):
            checkpoint = self.checkpoints.load(task_id)
            self.checkpoints.save_owned(
                checkpoint.model_copy(update={"budget_usage": usage.model_dump(mode="json")}),
                owner_id=ownership.owner_id,
                lease_id=ownership.lease_id,
                lease_expires_at=ownership.refreshed().expires_at,
            )
        task = self.repository.get(task_id)
        if task.status is not status:
            task = self.repository.transition(
                task_id, status, expected_version=task.version, reason=error.message
            )
        return AgentRunResult(
            task_id=task_id, status=task.status, succeeded=False, error=error, budget_usage=usage
        )

    async def _fail(
        self,
        task_id: str,
        error: AgentError,
        usage: BudgetUsage,
        results: dict[str, StepExecutionRecord] | None = None,
    ) -> AgentRunResult:
        # The last fenced checkpoint write already persisted usage at a safe boundary.
        # Do not let failure handling write without the caller's lease.
        task = self.repository.get(task_id)
        if task.status not in {TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.COMPLETED}:
            task = self.repository.transition(
                task_id,
                TaskStatus.FAILED,
                expected_version=task.version,
                error=error.to_task_error(),
            )
        usage.elapsed_seconds = usage.elapsed_seconds or 0.0
        return AgentRunResult(
            task_id=task_id,
            status=task.status,
            succeeded=False,
            error=error,
            step_results=results or {},
            budget_usage=usage,
        )


def _error(code: AgentErrorCode, message: str, step_id: str | None = None) -> AgentError:
    return AgentError(code=code, message=message, step_id=step_id)
