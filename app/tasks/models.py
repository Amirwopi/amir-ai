"""Typed task state models and explicit lifecycle transitions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class TaskStatus(StrEnum):
    CREATED = "created"
    ANALYZING = "analyzing"
    AWAITING_CLARIFICATION = "awaiting_clarification"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    READY = "ready"
    RUNNING = "running"
    VERIFYING = "verifying"
    RECOVERING = "recovering"
    REQUIRES_RECONCILIATION = "requires_reconciliation"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_type: str
    message: str
    step_id: str | None = None
    retryable: bool = False
    observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    details: dict[str, Any] = Field(default_factory=dict)


class Task(BaseModel):
    """Current task projection reconstructed from canonical task events."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_objective: str = Field(min_length=1)
    status: TaskStatus = TaskStatus.CREATED
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    session_id: str | None = None
    plan: dict[str, Any] | None = None
    execution_metadata: dict[str, Any] = Field(default_factory=dict)
    success_criteria: list[str] = Field(default_factory=list)
    error: TaskError | None = None
    checkpoint_ids: list[str] = Field(default_factory=list)
    related_event_ids: list[str] = Field(default_factory=list)
    version: int = 0

    def copy_for_transition(self, status: TaskStatus, *, event_id: str) -> Task:
        now = datetime.now(UTC)
        return self.model_copy(
            update={
                "status": status,
                "updated_at": now,
                "related_event_ids": [*self.related_event_ids, event_id],
                "version": self.version + 1,
            }
        )


ALLOWED_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.CREATED: frozenset({TaskStatus.ANALYZING, TaskStatus.FAILED, TaskStatus.CANCELLED}),
    TaskStatus.ANALYZING: frozenset(
        {
            TaskStatus.AWAITING_CLARIFICATION,
            TaskStatus.PLANNING,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        }
    ),
    TaskStatus.AWAITING_CLARIFICATION: frozenset({TaskStatus.ANALYZING, TaskStatus.CANCELLED}),
    TaskStatus.PLANNING: frozenset(
        {TaskStatus.AWAITING_APPROVAL, TaskStatus.READY, TaskStatus.FAILED, TaskStatus.CANCELLED}
    ),
    TaskStatus.AWAITING_APPROVAL: frozenset(
        {TaskStatus.READY, TaskStatus.PAUSED, TaskStatus.CANCELLED}
    ),
    TaskStatus.READY: frozenset({TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.PAUSED}),
    TaskStatus.RUNNING: frozenset(
        {
            TaskStatus.VERIFYING,
            TaskStatus.RECOVERING,
            TaskStatus.PAUSED,
            TaskStatus.FAILED,
            TaskStatus.CANCELLED,
        }
    ),
    TaskStatus.VERIFYING: frozenset(
        {TaskStatus.COMPLETED, TaskStatus.RECOVERING, TaskStatus.FAILED, TaskStatus.PAUSED}
    ),
    TaskStatus.RECOVERING: frozenset(
        {
            TaskStatus.READY,
            TaskStatus.RUNNING,
            TaskStatus.FAILED,
            TaskStatus.PAUSED,
            TaskStatus.CANCELLED,
            TaskStatus.REQUIRES_RECONCILIATION,
        }
    ),
    TaskStatus.REQUIRES_RECONCILIATION: frozenset(
        {TaskStatus.READY, TaskStatus.FAILED, TaskStatus.CANCELLED}
    ),
    TaskStatus.PAUSED: frozenset({TaskStatus.READY, TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.COMPLETED: frozenset(),
    TaskStatus.FAILED: frozenset({TaskStatus.RECOVERING, TaskStatus.CANCELLED}),
    TaskStatus.CANCELLED: frozenset(),
}
