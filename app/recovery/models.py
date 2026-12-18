"""Explicit reconciliation models for restart recovery of tasks and checkpoints.

These models describe the *outcome of inspecting* canonical task events and
checkpoint documents after a restart. They are deliberately value objects: the
recovery controller produces them and never mutates task state directly, so a
dry run is exactly the same inspection path without side effects.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.tasks import CheckpointRecord, ResumeDecision, TaskStatus


class IssueKind(StrEnum):
    """Categories of inconsistency found while reconciling recovery state."""

    MISSING_CHECKPOINT = "missing_checkpoint"
    ORPHANED_CHECKPOINT = "orphaned_checkpoint"
    INTERRUPTED_TASK = "interrupted_task"
    BOUNDARY_MISMATCH = "boundary_mismatch"
    INVALID_CHECKPOINT = "invalid_checkpoint"
    INVALID_EVENT_HISTORY = "invalid_event_history"
    STALE_LEASE = "stale_lease"
    LIVE_LEASE = "live_lease"


class IssueSeverity(StrEnum):
    """How strongly an issue constrains automatic recovery."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class RecoveryAction(StrEnum):
    """The reconciliation decision for a single task."""

    NONE = "none"
    RESUME_PENDING = "resume_pending"
    RESTART_REPEATABLE = "restart_repeatable"
    REQUIRE_HUMAN_REVIEW = "require_human_review"


class ReconciliationIssue(BaseModel):
    """One concrete inconsistency discovered during reconciliation."""

    model_config = ConfigDict(extra="forbid")

    kind: IssueKind
    severity: IssueSeverity
    task_id: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    detail: str | None = None
    checkpoint_id: str | None = None
    event_id: str | None = None
    resume_decision: ResumeDecision | None = None

    @property
    def requires_human_reconciliation(self) -> bool:
        return self.severity is IssueSeverity.CRITICAL


class TaskReconciliation(BaseModel):
    """Reconciliation result for one task identity."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1)
    status: TaskStatus | None = None
    has_checkpoint: bool = False
    checkpoint_id: str | None = None
    resume_decision: ResumeDecision | None = None
    action: RecoveryAction = RecoveryAction.NONE
    auto_recoverable: bool = False
    requires_human_reconciliation: bool = False
    issues: list[ReconciliationIssue] = Field(default_factory=list)


class ReconciliationReport(BaseModel):
    """Whole-run reconciliation result, safe to serialize for operators."""

    model_config = ConfigDict(extra="forbid")

    report_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    dry_run: bool = True
    tasks: list[TaskReconciliation] = Field(default_factory=list)
    issues: list[ReconciliationIssue] = Field(default_factory=list)
    recorded_event_ids: list[str] = Field(default_factory=list)

    @property
    def task_count(self) -> int:
        return len(self.tasks)

    def issues_for(self, task_id: str) -> list[ReconciliationIssue]:
        return [issue for issue in self.issues if issue.task_id == task_id]

    def requires_human_reconciliation(self) -> list[TaskReconciliation]:
        return [task for task in self.tasks if task.requires_human_reconciliation]

    def auto_recoverable(self) -> list[TaskReconciliation]:
        return [task for task in self.tasks if task.auto_recoverable]


def checkpoint_resume_decision(checkpoint: CheckpointRecord) -> ResumeDecision:
    """Expose the canonical decision helper without duplicating its policy."""

    return checkpoint.resume_decision()
