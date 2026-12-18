"""Approved-replan execution: the bounded bridge from approval to runtime.

``ReplanStore.decide`` records an explicit human approval but never executes.
This module closes that gap in a bounded, auditable, idempotent way: an
approved proposal is executed at most once per proposal, at most
``max_executions_per_task`` times per task, through an application-owned
runner (typically the Agent Core with approval granted). The runner may be
sync or async. Structural plan validation happens before the runner is
invoked; runner failures and invalid plans are recorded as typed FAILED
executions with a canonical audit event instead of mutating task state
blindly.
"""

from __future__ import annotations

import inspect
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import EventStore, JsonlRecordStore

from .replanning import ReplanStatus, ReplanStore

REPLAN_EXECUTED_EVENT = "autonomy.replan_executed"


class ExecutionStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ReplanExecutionRecord(BaseModel):
    """One immutable execution outcome for an approved replan proposal."""

    model_config = ConfigDict(extra="forbid")

    record_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    proposal_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    plan_id: str | None = None
    status: ExecutionStatus
    error: str | None = Field(default=None, max_length=2_000)
    result: Any = None
    executor_identity: str = Field(min_length=1, max_length=128)
    executed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReplanBudgetError(RuntimeError):
    """The per-task replanning execution budget is exhausted."""


class ReplanExecutor:
    """Execute approved replan proposals exactly once, bounded per task."""

    def __init__(
        self,
        store: ReplanStore,
        events: EventStore,
        path: Path,
        *,
        runner: Callable[[str, Any], Any],
        max_executions_per_task: int = 1,
    ) -> None:
        if max_executions_per_task < 1:
            raise ValueError("max_executions_per_task must be positive")
        self.store = store
        self.events = events
        self._records = JsonlRecordStore(path, ReplanExecutionRecord)
        self.runner = runner
        self.max_executions_per_task = max_executions_per_task

    @property
    def path(self) -> Path:
        return self._records.path

    def executions(self) -> list[ReplanExecutionRecord]:
        return self._records.list_records()

    def execution_for(self, proposal_id: str) -> ReplanExecutionRecord | None:
        return next((item for item in self.executions() if item.proposal_id == proposal_id), None)

    async def execute_approved(
        self, proposal_id: str, *, executor_identity: str
    ) -> ReplanExecutionRecord:
        if not executor_identity.strip():
            raise ValueError("execution requires an executor identity")
        proposal = next(
            (item for item in self.store.proposals() if item.proposal_id == proposal_id), None
        )
        if proposal is None:
            raise KeyError(proposal_id)
        if proposal.status is not ReplanStatus.APPROVED:
            raise ValueError(f"proposal {proposal_id} is {proposal.status.value}, not approved")
        existing = self.execution_for(proposal_id)
        if existing is not None:
            return existing  # idempotent replay of an already-executed approval
        executed_for_task = sum(1 for item in self.executions() if item.task_id == proposal.task_id)
        if executed_for_task >= self.max_executions_per_task:
            raise ReplanBudgetError(
                f"replanning execution budget exhausted for task {proposal.task_id}"
            )
        record = await self._run(proposal_id, proposal, executor_identity.strip())
        return record

    async def _run(
        self, proposal_id: str, proposal, executor_identity: str
    ) -> ReplanExecutionRecord:
        from app.agent import ExecutionPlan

        try:
            plan = ExecutionPlan.model_validate(proposal.proposed_plan)
        except Exception as exc:
            return self._record_failure(
                proposal_id,
                proposal.task_id,
                executor_identity,
                f"invalid proposed plan: {type(exc).__name__}",
            )
        try:
            outcome = self.runner(proposal.task_id, plan)
            if inspect.isawaitable(outcome):
                outcome = await outcome
        except Exception as exc:
            return self._record_failure(
                proposal_id,
                proposal.task_id,
                executor_identity,
                f"{type(exc).__name__}: {exc}",
                plan_id=plan.plan_id,
            )
        record = ReplanExecutionRecord(
            proposal_id=proposal_id,
            task_id=proposal.task_id,
            plan_id=plan.plan_id,
            status=ExecutionStatus.SUCCEEDED,
            result=outcome,
            executor_identity=executor_identity,
        )
        persisted = self._records.append(record)
        self.events.append_event(
            event_type=REPLAN_EXECUTED_EVENT,
            payload={
                "proposal_id": proposal_id,
                "task_id": proposal.task_id,
                "plan_id": plan.plan_id,
                "status": ExecutionStatus.SUCCEEDED.value,
                "executor_identity": executor_identity,
            },
        )
        return persisted

    def _record_failure(
        self,
        proposal_id: str,
        task_id: str,
        executor_identity: str,
        error: str,
        *,
        plan_id: str | None = None,
    ) -> ReplanExecutionRecord:
        record = ReplanExecutionRecord(
            proposal_id=proposal_id,
            task_id=task_id,
            plan_id=plan_id,
            status=ExecutionStatus.FAILED,
            error=error[:2_000],
            executor_identity=executor_identity,
        )
        persisted = self._records.append(record)
        self.events.append_event(
            event_type=REPLAN_EXECUTED_EVENT,
            payload={
                "proposal_id": proposal_id,
                "task_id": task_id,
                "plan_id": plan_id,
                "status": ExecutionStatus.FAILED.value,
                "error": error[:2_000],
                "executor_identity": executor_identity,
            },
        )
        return persisted
