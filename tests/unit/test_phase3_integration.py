from pathlib import Path

from app.persistence import EventStore
from app.recovery import RecoveryAction, RecoveryController
from app.tasks import CheckpointRecord, CheckpointStore, TaskRepository, TaskStatus
from app.tools import build_readonly_registry
from app.verification import FileContentRule, VerificationEngine, VerificationStatus


def _running_task(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    repository = TaskRepository(events)
    task = repository.create("verify a local artifact", task_id="task-phase3")
    for status in (
        TaskStatus.ANALYZING,
        TaskStatus.PLANNING,
        TaskStatus.READY,
        TaskStatus.RUNNING,
    ):
        task = repository.transition(task.task_id, status, expected_version=task.version)
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    return events, repository, task, checkpoints


def test_verification_history_and_tool_audit_share_canonical_event_store(tmp_path: Path):
    events, _, task, _ = _running_task(tmp_path)
    artifact = tmp_path / "artifact.txt"
    artifact.write_text("verified", encoding="utf-8")

    verification = VerificationEngine(tmp_path, events=events).verify(
        FileContentRule(rule_id="artifact-content", path="artifact.txt", expected="verified"),
        task_id=task.task_id,
        correlation_id="corr-phase3",
    )
    registry = build_readonly_registry(events, [tmp_path])
    tool_result = registry.invoke(
        {
            "tool_name": "filesystem.read_text_file",
            "arguments": {"path": "artifact.txt"},
            "task_id": task.task_id,
            "correlation_id": "corr-phase3",
        }
    )

    assert verification.status is VerificationStatus.PASS
    assert tool_result.succeeded
    records = events.list_records()
    verification_event = next(
        record for record in records if record.event_type == "task.verification_recorded"
    )
    audit_event = next(record for record in records if record.event_type == "tool.invocation")
    assert verification_event.task_id == task.task_id
    assert verification_event.correlation_id == "corr-phase3"
    assert audit_event.task_id == task.task_id
    assert audit_event.correlation_id == "corr-phase3"
    assert verification_event.payload["status"] == "PASS"
    assert audit_event.payload["status"] == "succeeded"


def test_recovery_report_keeps_uncertain_work_out_of_automatic_execution(tmp_path: Path):
    events, repository, task, checkpoints = _running_task(tmp_path)
    checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            active_step_id="non-repeatable-step",
            active_step_repeatable=False,
            pending_step_ids=["non-repeatable-step"],
        )
    )

    report = RecoveryController(repository, checkpoints).reconcile(dry_run=True)

    item = next(result for result in report.tasks if result.task_id == task.task_id)
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert item.requires_human_reconciliation is True
    assert item.auto_recoverable is False
    assert not any(event.event_type == "task.recovery_attempted" for event in events.list_records())
