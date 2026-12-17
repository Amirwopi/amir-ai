"""Application-owned task submission and bounded execution facade."""

from __future__ import annotations

from pathlib import Path

from app.persistence import EventStore
from app.recovery import RecoveryAction, RecoveryController
from app.tasks import CheckpointStore, Task, TaskRepository, TaskStatus
from app.tools import ToolRegistry
from app.verification import VerificationEngine

from .contracts import AgentBudgets, AgentError, AgentErrorCode, AgentRunResult, ExecutionPlan
from .control import ControlToken
from .executor import BoundedExecutor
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

    async def run(self, task_id: str, plan: ExecutionPlan) -> AgentRunResult:
        control = self._controls.setdefault(task_id, ControlToken())
        return await self.executor.execute(task_id, plan, control=control)

    async def resume(self, task_id: str, plan: ExecutionPlan) -> AgentRunResult:
        task = self.repository.get(task_id)
        if task.status is TaskStatus.PAUSED:
            self._controls[task_id] = ControlToken()
            return await self.executor.execute(task_id, plan, control=self._controls[task_id])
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
            return await self.executor.execute(task_id, plan, control=self._controls[task_id])
        return await self.run(task_id, plan)

    def request_pause(self, task_id: str) -> Task:
        self._controls.setdefault(task_id, ControlToken()).pause()
        return self.repository.get(task_id)

    def request_cancel(self, task_id: str) -> Task:
        self._controls.setdefault(task_id, ControlToken()).cancel()
        return self.repository.get(task_id)

    def task(self, task_id: str) -> Task:
        return self.repository.get(task_id)
