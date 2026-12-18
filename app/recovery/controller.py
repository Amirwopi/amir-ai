"""Restart reconciliation between canonical task events and checkpoint documents.

The controller inspects both persisted sources without trusting either one
alone. It never mutates task status or checkpoint documents; recovery is
expressed as explicit per-task decisions. In non-dry-run mode it records one
canonical ``task.recovery_attempted`` event per task that required inspection
or action so the attempt itself is auditable in the append-only event stream.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import ValidationError

from app.persistence import EventRecord, EventStore
from app.tasks import (
    CheckpointRecord,
    CheckpointStore,
    ResumeDecision,
    TaskRepository,
    TaskStatus,
    lease_holder_is_stale,
)
from app.tasks.repository import TaskHistoryCorruptionError

from .models import (
    IssueKind,
    IssueSeverity,
    ReconciliationIssue,
    ReconciliationReport,
    RecoveryAction,
    TaskReconciliation,
)

RECOVERY_ATTEMPT_EVENT = "task.recovery_attempted"

#: Task states that represent in-flight work likely interrupted by a restart.
INTERRUPTED_STATUSES: frozenset[TaskStatus] = frozenset(
    {
        TaskStatus.RUNNING,
        TaskStatus.VERIFYING,
        TaskStatus.RECOVERING,
    }
)

_SAFE_CHECKPOINT_FILENAME = re.compile(r"^[A-Za-z0-9_-]+\.json$")


@dataclass(frozen=True)
class _ScannedCheckpoint:
    """One direct child of the checkpoint directory, safely read."""

    filename: str
    task_id_hint: str
    record: CheckpointRecord | None = None
    error: str | None = None


class RecoveryController:
    """Reconcile task event history with per-task checkpoint documents.

    Accepts either a ``TaskRepository`` or a raw ``EventStore`` as the first
    argument so callers can integrate at either layer. When an ``EventStore``
    is supplied, a ``TaskRepository`` view is constructed over the same store.
    """

    def __init__(
        self,
        events: EventStore | TaskRepository | None = None,
        checkpoints: CheckpointStore | None = None,
        *,
        repository: TaskRepository | None = None,
    ) -> None:
        if checkpoints is None:
            raise TypeError("checkpoints is required")
        if repository is not None:
            if events is not None:
                raise TypeError("provide either events or repository, not both")
            events = repository
        if events is None:
            raise TypeError("events or repository is required")
        if isinstance(events, TaskRepository):
            self.repository = events
            self.events = events.events
        elif isinstance(events, EventStore):
            self.events = events
            self.repository = TaskRepository(events)
        else:
            raise TypeError("expected an EventStore or TaskRepository")
        self.checkpoints = checkpoints

    def reconcile(self, dry_run: bool = True) -> ReconciliationReport:
        """Inspect recovery state and optionally record canonical attempt events."""

        if dry_run:
            return self._reconcile(dry_run=True)
        # Hold the event-store cross-process lock across inspection and append
        # so competing writers cannot interleave with the recorded attempt.
        with self.events.exclusive():
            return self._reconcile(dry_run=False)

    def _reconcile(self, *, dry_run: bool) -> ReconciliationReport:
        events_by_task = self._events_by_task()
        scanned_by_task, invalid_hints = self._scan_checkpoints()

        task_ids = sorted(set(events_by_task) | set(scanned_by_task) | invalid_hints)
        tasks: list[TaskReconciliation] = []
        all_issues: list[ReconciliationIssue] = []
        recorded_event_ids: list[str] = []

        for task_id in task_ids:
            task_result = self._reconcile_task(
                task_id,
                events_by_task.get(task_id, []),
                scanned_by_task.get(task_id, []),
            )
            tasks.append(task_result)
            all_issues.extend(task_result.issues)

        if not dry_run:
            for task_result in tasks:
                if not task_result.issues and task_result.action is RecoveryAction.NONE:
                    continue
                event = self.events.append_unlocked(
                    EventRecord(
                        event_type=RECOVERY_ATTEMPT_EVENT,
                        task_id=task_result.task_id if task_result.status is not None else None,
                        payload={
                            "task_id": task_result.task_id,
                            "action": task_result.action.value,
                            "status": (
                                task_result.status.value if task_result.status is not None else None
                            ),
                            "checkpoint_id": task_result.checkpoint_id,
                            "resume_decision": (
                                task_result.resume_decision.value
                                if task_result.resume_decision is not None
                                else None
                            ),
                            "issue_kinds": [issue.kind.value for issue in task_result.issues],
                            "auto_recoverable": task_result.auto_recoverable,
                            "requires_human_reconciliation": (
                                task_result.requires_human_reconciliation
                            ),
                            "dry_run": False,
                        },
                    )
                )
                recorded_event_ids.append(event.event_id)

        return ReconciliationReport(
            dry_run=dry_run,
            tasks=tasks,
            issues=all_issues,
            recorded_event_ids=recorded_event_ids,
        )

    def _events_by_task(self) -> dict[str, list[EventRecord]]:
        grouped: dict[str, list[EventRecord]] = {}
        for event in self.events.iter_records():
            if event.task_id:
                grouped.setdefault(event.task_id, []).append(event)
        return grouped

    def _scan_checkpoints(self) -> tuple[dict[str, list[_ScannedCheckpoint]], set[str]]:
        """Safely read checkpoint documents directly under the store directory.

        Only regular, non-symlink ``*.json`` files whose resolved parent is the
        checkpoint directory are read. Unsafe entries are never followed.
        """

        directory = self.checkpoints.directory
        by_task: dict[str, list[_ScannedCheckpoint]] = {}
        invalid_hints: set[str] = set()
        if not directory.is_dir():
            return by_task, invalid_hints
        try:
            directory_resolved = directory.resolve()
            entries = sorted(directory.iterdir(), key=lambda entry: entry.name)
        except OSError:
            return by_task, invalid_hints

        for entry in entries:
            name = entry.name
            if name.startswith(".") or not _SAFE_CHECKPOINT_FILENAME.fullmatch(name):
                continue
            try:
                if entry.is_symlink() or not entry.is_file():
                    continue
                if entry.resolve().parent != directory_resolved:
                    continue
                text = entry.read_text(encoding="utf-8")
                record = CheckpointRecord.model_validate_json(text)
            except (OSError, ValidationError, ValueError) as exc:
                hint = name.removesuffix(".json")
                by_task.setdefault(hint, []).append(
                    _ScannedCheckpoint(
                        filename=name,
                        task_id_hint=hint,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
                invalid_hints.add(hint)
                continue

            scanned = _ScannedCheckpoint(
                filename=name,
                task_id_hint=record.task_id,
                record=record,
            )
            by_task.setdefault(record.task_id, []).append(scanned)
        return by_task, invalid_hints

    def _reconcile_task(
        self,
        task_id: str,
        events: list[EventRecord],
        scanned: list[_ScannedCheckpoint],
    ) -> TaskReconciliation:
        issues: list[ReconciliationIssue] = []

        status: TaskStatus | None = None
        if events:
            try:
                status = self.repository.get(task_id).status
            except (TaskHistoryCorruptionError, ValueError, ValidationError) as exc:
                issues.append(
                    ReconciliationIssue(
                        kind=IssueKind.INVALID_EVENT_HISTORY,
                        severity=IssueSeverity.CRITICAL,
                        task_id=task_id,
                        summary="task event history cannot be replayed",
                        detail=str(exc),
                    )
                )

        records = [item for item in scanned if item.record is not None]
        invalid = [item for item in scanned if item.error is not None]
        for item in invalid:
            issues.append(
                ReconciliationIssue(
                    kind=IssueKind.INVALID_CHECKPOINT,
                    severity=IssueSeverity.CRITICAL,
                    task_id=task_id,
                    summary="checkpoint document is unreadable or schema-invalid",
                    detail=item.error,
                )
            )

        if len(scanned) > 1:
            issues.append(
                ReconciliationIssue(
                    kind=IssueKind.BOUNDARY_MISMATCH,
                    severity=IssueSeverity.CRITICAL,
                    task_id=task_id,
                    summary="multiple checkpoint documents claim the same task",
                    detail="files: " + ", ".join(item.filename for item in scanned),
                )
            )

        record = records[0].record if records else None
        if record is not None and record.owner_id is not None:
            if lease_holder_is_stale(record):
                issues.append(
                    ReconciliationIssue(
                        kind=IssueKind.STALE_LEASE,
                        severity=IssueSeverity.WARNING,
                        task_id=task_id,
                        summary=(
                            "checkpoint lease is expired or its owner process no longer exists"
                        ),
                        detail=f"owner_id: {record.owner_id}",
                        checkpoint_id=record.checkpoint_id,
                        resume_decision=record.resume_decision(),
                    )
                )
            else:
                issues.append(
                    ReconciliationIssue(
                        kind=IssueKind.LIVE_LEASE,
                        severity=IssueSeverity.INFO,
                        task_id=task_id,
                        summary="checkpoint lease is held by a live owner process",
                        detail=f"owner_id: {record.owner_id}",
                        checkpoint_id=record.checkpoint_id,
                        resume_decision=record.resume_decision(),
                    )
                )
        checkpoint_events = [
            event for event in events if event.event_type == "task.checkpoint_recorded"
        ]
        latest_checkpoint_event = checkpoint_events[-1] if checkpoint_events else None

        if record is not None:
            if latest_checkpoint_event is None:
                if events:
                    issues.append(
                        ReconciliationIssue(
                            kind=IssueKind.BOUNDARY_MISMATCH,
                            severity=IssueSeverity.CRITICAL,
                            task_id=task_id,
                            summary="checkpoint document has no canonical checkpoint event",
                            checkpoint_id=record.checkpoint_id,
                        )
                    )
            else:
                mismatched_fields = self._checkpoint_event_mismatches(
                    record, latest_checkpoint_event
                )
                if mismatched_fields:
                    issues.append(
                        ReconciliationIssue(
                            kind=IssueKind.BOUNDARY_MISMATCH,
                            severity=IssueSeverity.CRITICAL,
                            task_id=task_id,
                            summary="checkpoint document does not match its latest event",
                            detail="mismatched fields: " + ", ".join(mismatched_fields),
                            checkpoint_id=record.checkpoint_id,
                            event_id=latest_checkpoint_event.event_id,
                            resume_decision=record.resume_decision(),
                        )
                    )
            if not events:
                issues.append(
                    ReconciliationIssue(
                        kind=IssueKind.ORPHANED_CHECKPOINT,
                        severity=IssueSeverity.CRITICAL,
                        task_id=task_id,
                        summary="checkpoint document has no task event stream",
                        checkpoint_id=record.checkpoint_id,
                        resume_decision=record.resume_decision(),
                    )
                )
        elif latest_checkpoint_event is not None and not invalid:
            issues.append(
                ReconciliationIssue(
                    kind=IssueKind.MISSING_CHECKPOINT,
                    severity=IssueSeverity.CRITICAL,
                    task_id=task_id,
                    summary="checkpoint event references a missing checkpoint document",
                    checkpoint_id=_string_or_none(
                        latest_checkpoint_event.payload.get("checkpoint_id")
                    ),
                    event_id=latest_checkpoint_event.event_id,
                )
            )

        interrupted = status in INTERRUPTED_STATUSES
        if interrupted:
            issues.append(
                ReconciliationIssue(
                    kind=IssueKind.INTERRUPTED_TASK,
                    severity=IssueSeverity.WARNING,
                    task_id=task_id,
                    summary=f"task was left in {status.value} state after restart"
                    if status is not None
                    else "task was left in an interrupted state",
                    checkpoint_id=record.checkpoint_id if record is not None else None,
                    resume_decision=record.resume_decision() if record is not None else None,
                )
            )
            if record is None and latest_checkpoint_event is None and not invalid:
                issues.append(
                    ReconciliationIssue(
                        kind=IssueKind.MISSING_CHECKPOINT,
                        severity=IssueSeverity.CRITICAL,
                        task_id=task_id,
                        summary="interrupted task has no checkpoint document",
                    )
                )

        resume_decision = record.resume_decision() if record is not None else None
        has_critical_issue = any(issue.severity is IssueSeverity.CRITICAL for issue in issues)
        if has_critical_issue:
            action = RecoveryAction.REQUIRE_HUMAN_REVIEW
            auto_recoverable = False
            requires_human = True
        elif interrupted:
            if record is None:
                action = RecoveryAction.REQUIRE_HUMAN_REVIEW
                auto_recoverable = False
                requires_human = True
            elif resume_decision is ResumeDecision.RESTART_REPEATABLE:
                action = RecoveryAction.RESTART_REPEATABLE
                auto_recoverable = True
                requires_human = False
            elif resume_decision is ResumeDecision.RESUME_PENDING:
                action = RecoveryAction.RESUME_PENDING
                auto_recoverable = True
                requires_human = False
            else:
                action = RecoveryAction.REQUIRE_HUMAN_REVIEW
                auto_recoverable = False
                requires_human = True
        else:
            action = RecoveryAction.NONE
            auto_recoverable = False
            requires_human = False

        return TaskReconciliation(
            task_id=task_id,
            status=status,
            has_checkpoint=record is not None or bool(scanned),
            checkpoint_id=record.checkpoint_id if record is not None else None,
            resume_decision=resume_decision,
            action=action,
            auto_recoverable=auto_recoverable,
            requires_human_reconciliation=requires_human,
            issues=issues,
        )

    @staticmethod
    def _checkpoint_event_mismatches(
        record: CheckpointRecord,
        event: EventRecord,
    ) -> list[str]:
        payload = event.payload
        mismatched: list[str] = []
        if payload.get("checkpoint_id") != record.checkpoint_id:
            mismatched.append("checkpoint_id")
        if payload.get("active_step_id") != record.active_step_id:
            mismatched.append("active_step_id")
        if payload.get("last_completed_step_id") != record.last_completed_step_id:
            mismatched.append("last_completed_step_id")
        if payload.get("resume_decision") != record.resume_decision().value:
            mismatched.append("resume_decision")
        if payload.get("active_operation_id") != record.active_operation_id:
            mismatched.append("active_operation_id")
        if payload.get("active_idempotency_key") != record.active_idempotency_key:
            mismatched.append("active_idempotency_key")
        if record.source_event_id != event.event_id:
            mismatched.append("source_event_id")
        return mismatched


def _string_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None
