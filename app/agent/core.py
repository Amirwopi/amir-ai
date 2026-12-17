"""Application-owned task submission and bounded execution facade."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from app.inference import ModelProvider
from app.persistence import EventStore
from app.recovery import RecoveryAction, RecoveryController
from app.tasks import CheckpointStore, Task, TaskRepository, TaskStatus
from app.tools import ToolRegistry
from app.verification import VerificationEngine

from .analyzer import TaskAnalyzer
from .contracts import (
    AgentBudgets,
    AgentError,
    AgentErrorCode,
    AgentPreparationResult,
    AgentRunResult,
    ExecutionPlan,
)
from .control import ControlToken, OwnershipLease
from .executor import BoundedExecutor
from .planner import StructuredPlanner
from .policy import ExecutionPolicy


class AgentCore:
    """Runs explicit validated plans while keeping inference replaceable."""

    def __init__(
        self,
        events: EventStore,
        checkpoints: CheckpointStore,
        registry: ToolRegistry,
        *,
        budgets: AgentBudgets | None = None,
        policy: ExecutionPolicy | None = None,
        workspace_root: str | Path | None = None,
    ) -> None:
        self.events = events
        self.repository = TaskRepository(events)
        self.checkpoints = checkpoints
        self.registry = registry
        self.budgets = budgets or AgentBudgets()
        self.policy = policy or ExecutionPolicy()
        self.verifier = VerificationEngine(workspace_root or checkpoints.directory, events=events)
        self._controls: dict[str, ControlToken] = {}
        self._ownership: dict[str, OwnershipLease] = {}
        self.analyzer = TaskAnalyzer()
        self.planner = StructuredPlanner()
        self.executor = BoundedExecutor(
            self.repository,
            checkpoints,
            events,
            registry,
            self.verifier,
            budgets=self.budgets,
            policy=self.policy,
        )

    def submit(
        self,
        objective: str,
        *,
        success_criteria: tuple[str, ...] | list[str] = (),
        task_id: str | None = None,
        session_id: str | None = None,
    ) -> Task:
        return self.repository.create(
            objective,
            success_criteria=success_criteria,
            task_id=task_id,
            session_id=session_id,
        )

    async def prepare(
        self,
        task_id: str,
        *,
        provider: ModelProvider,
        clarification_answers: Mapping[str, str] | None = None,
    ) -> AgentPreparationResult:
        """Analyze and plan without executing any tool.

        The method is deliberately separate from ``run``: model output cannot
        authorize an action until analysis and plan validation both succeed.
        """

        task = self.repository.get(task_id)
        analysis = await self.analyzer.analyze(
            task,
            provider=provider,
            budgets=self.budgets,
            clarification_answers=clarification_answers,
        )
        if not analysis.supported or analysis.requires_clarification:
            return AgentPreparationResult(task_id=task_id, analysis=analysis)
        planning = await self.planner.plan_from_provider(
            task_id,
            analysis,
            provider=provider,
            registry=self.registry,
            budgets=self.budgets,
        )
        return AgentPreparationResult(task_id=task_id, analysis=analysis, planning=planning)

    async def run(
        self,
        task_id: str,
        plan: ExecutionPlan,
        *,
        approval_granted: bool = False,
    ) -> AgentRunResult:
        control = self._controls.setdefault(task_id, ControlToken())
        ownership = self._ownership.setdefault(task_id, OwnershipLease.create())
        return await self.executor.execute(
            task_id,
            plan,
            control=control,
            approval_granted=approval_granted,
            ownership=ownership,
        )

    async def resume(
        self,
        task_id: str,
        plan: ExecutionPlan,
        *,
        approval_granted: bool = False,
    ) -> AgentRunResult:
        task = self.repository.get(task_id)
        if task.status is TaskStatus.AWAITING_APPROVAL:
            if not approval_granted:
                return AgentRunResult(
                    task_id=task_id,
                    status=task.status,
                    succeeded=False,
                    error=AgentError(
                        code=AgentErrorCode.APPROVAL_REQUIRED,
                        message="plan approval is required",
                    ),
                )
            task = self.repository.transition(
                task_id, TaskStatus.READY, expected_version=task.version
            )
            self._controls[task_id] = ControlToken()
            self._ownership[task_id] = self._ownership.get(task_id, OwnershipLease.create())
            return await self.executor.execute(
                task_id,
                plan,
                control=self._controls[task_id],
                approval_granted=True,
                ownership=self._ownership[task_id],
            )
        if task.status is TaskStatus.PAUSED:
            self._controls[task_id] = ControlToken()
            self._ownership[task_id] = self._ownership.get(task_id, OwnershipLease.create())
            return await self.executor.execute(
                task_id,
                plan,
                control=self._controls[task_id],
                ownership=self._ownership[task_id],
            )
        if task.status in {TaskStatus.RUNNING, TaskStatus.VERIFYING, TaskStatus.RECOVERING}:
            report = RecoveryController(self.events, self.checkpoints).reconcile(dry_run=True)
            item = next((entry for entry in report.tasks if entry.task_id == task_id), None)
            if item is None or item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW:
                error = AgentError(
                    code=AgentErrorCode.RECONCILIATION_REQUIRED,
                    message="restart recovery requires human reconciliation",
                    details={
                        "action": item.action.value
                        if item is not None
                        else "missing_reconciliation",
                        "resume_decision": (
                            item.resume_decision.value
                            if item is not None and item.resume_decision is not None
                            else None
                        ),
                    },
                )
                return AgentRunResult(
                    task_id=task_id,
                    status=task.status,
                    succeeded=False,
                    error=error,
                    reconciliation_required=True,
                )
            task = self.repository.transition(
                task_id, TaskStatus.RECOVERING, expected_version=task.version
            )
            task = self.repository.transition(
                task_id, TaskStatus.READY, expected_version=task.version
            )
            self._controls[task_id] = ControlToken()
            self._ownership[task_id] = self._ownership.get(task_id, OwnershipLease.create())
            return await self.executor.execute(
                task_id,
                plan,
                control=self._controls[task_id],
                ownership=self._ownership[task_id],
            )
        return await self.run(task_id, plan, approval_granted=approval_granted)

    def request_pause(self, task_id: str) -> Task:
        self._controls.setdefault(task_id, ControlToken()).pause()
        return self.repository.get(task_id)

    def request_cancel(self, task_id: str) -> Task:
        self._controls.setdefault(task_id, ControlToken()).cancel()
        return self.repository.get(task_id)

    def task(self, task_id: str) -> Task:
        return self.repository.get(task_id)
