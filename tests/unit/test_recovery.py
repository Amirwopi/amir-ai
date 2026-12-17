import json
from pathlib import Path

from app.persistence import EventStore
from app.recovery import (
    RECOVERY_ATTEMPT_EVENT,
    IssueKind,
    IssueSeverity,
    RecoveryAction,
    RecoveryController,
)
from app.tasks import (
    CheckpointRecord,
    CheckpointStore,
    ResumeDecision,
    TaskRepository,
    TaskStatus,
)


def make_env(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    repo = TaskRepository(events)
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    controller = RecoveryController(repo, checkpoints)
    return repo, events, checkpoints, controller


def make_running_task(repo: TaskRepository, *, task_id: str | None = None):
    task = repo.create("run bounded step", task_id=task_id)
    for status in (
        TaskStatus.ANALYZING,
        TaskStatus.PLANNING,
        TaskStatus.READY,
        TaskStatus.RUNNING,
    ):
        task = repo.transition(task.task_id, status, expected_version=task.version)
    return task


def checkpoint_path(checkpoints: CheckpointStore, task_id: str) -> Path:
    safe = "".join(ch for ch in task_id if ch.isalnum() or ch in "-_")
    return checkpoints.directory / f"{safe}.json"


def test_dry_run_detects_repeatable_restart_without_writing(tmp_path: Path):
    repo, events, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    saved = checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            last_completed_step_id="step-0",
            pending_step_ids=["step-1"],
            active_step_id="step-1",
            active_step_repeatable=True,
        )
    )
    events_before = len(events.list_records())
    checkpoint_text = checkpoint_path(checkpoints, task.task_id).read_text(encoding="utf-8")

    report = controller.reconcile(dry_run=True)

    assert report.dry_run is True
    assert report.recorded_event_ids == []
    assert len(events.list_records()) == events_before
    assert checkpoint_path(checkpoints, task.task_id).read_text(encoding="utf-8") == checkpoint_text
    assert repo.get(task.task_id).status is TaskStatus.RUNNING

    item = report.tasks[0]
    assert item.task_id == task.task_id
    assert item.status is TaskStatus.RUNNING
    assert item.has_checkpoint is True
    assert item.checkpoint_id == saved.checkpoint_id
    assert item.resume_decision is ResumeDecision.RESTART_REPEATABLE
    assert item.action is RecoveryAction.RESTART_REPEATABLE
    assert item.auto_recoverable is True
    assert item.requires_human_reconciliation is False
    assert [issue.kind for issue in item.issues] == [IssueKind.INTERRUPTED_TASK]
    assert report.issues == item.issues


def test_non_repeatable_interruption_requires_human_reconciliation(tmp_path: Path):
    repo, events, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            pending_step_ids=["step-1"],
            active_step_id="step-1",
            active_step_repeatable=False,
        )
    )

    report = controller.reconcile(dry_run=False)

    item = report.tasks[0]
    assert item.resume_decision is ResumeDecision.INSPECT_INTERRUPTED
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert item.auto_recoverable is False
    assert item.requires_human_reconciliation is True
    assert any(issue.kind is IssueKind.INTERRUPTED_TASK for issue in item.issues)
    assert len(report.recorded_event_ids) == 1

    attempt = events.list_records()[-1]
    assert attempt.event_id == report.recorded_event_ids[0]
    assert attempt.event_type == RECOVERY_ATTEMPT_EVENT
    assert attempt.task_id == task.task_id
    assert attempt.payload["action"] == RecoveryAction.REQUIRE_HUMAN_REVIEW.value
    assert attempt.payload["resume_decision"] == ResumeDecision.INSPECT_INTERRUPTED.value
    assert attempt.payload["requires_human_reconciliation"] is True
    assert attempt.payload["dry_run"] is False


def test_non_dry_run_records_canonical_jsonl_recovery_event(tmp_path: Path):
    repo, events, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    saved = checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            pending_step_ids=["step-1"],
            active_step_id="step-1",
            active_step_repeatable=True,
        )
    )

    report = controller.reconcile(dry_run=False)

    assert report.dry_run is False
    assert len(report.recorded_event_ids) == 1
    lines = events.path.read_text(encoding="utf-8").splitlines()
    assert all(json.loads(line)["event_type"] for line in lines)
    occurrence = json.loads(lines[-1])
    assert occurrence["event_type"] == RECOVERY_ATTEMPT_EVENT
    assert occurrence["task_id"] == task.task_id
    assert occurrence["payload"]["checkpoint_id"] == saved.checkpoint_id
    assert occurrence["payload"]["action"] == RecoveryAction.RESTART_REPEATABLE.value
    assert occurrence["payload"]["auto_recoverable"] is True

    reopened = EventStore(tmp_path / "events.jsonl").list_records()
    assert reopened[-1].event_id == report.recorded_event_ids[0]


def test_pending_checkpoint_can_resume_without_human_review(tmp_path: Path):
    repo, _, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    checkpoints.save(CheckpointRecord(task_id=task.task_id, pending_step_ids=["step-1"]))

    report = controller.reconcile(dry_run=True)

    item = report.tasks[0]
    assert item.resume_decision is ResumeDecision.RESUME_PENDING
    assert item.action is RecoveryAction.RESUME_PENDING
    assert item.auto_recoverable is True
    assert item.requires_human_reconciliation is False


def test_missing_checkpoint_file_is_detected_for_recorded_event(tmp_path: Path):
    repo, _, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            active_step_id="step-1",
            active_step_repeatable=True,
        )
    )
    checkpoints.delete(task.task_id)

    report = controller.reconcile(dry_run=True)

    item = report.tasks[0]
    assert item.has_checkpoint is False
    assert item.checkpoint_id is None
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert item.requires_human_reconciliation is True
    kinds = [issue.kind for issue in item.issues]
    assert IssueKind.MISSING_CHECKPOINT in kinds
    assert IssueKind.INTERRUPTED_TASK in kinds
    missing = next(issue for issue in item.issues if issue.kind is IssueKind.MISSING_CHECKPOINT)
    assert missing.severity is IssueSeverity.CRITICAL


def test_interrupted_task_without_any_checkpoint_requires_human_reconciliation(tmp_path: Path):
    repo, _, _, controller = make_env(tmp_path)
    task = make_running_task(repo)

    report = controller.reconcile(dry_run=True)

    item = report.tasks[0]
    assert task.task_id == item.task_id
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert item.auto_recoverable is False
    kinds = [issue.kind for issue in item.issues]
    assert IssueKind.INTERRUPTED_TASK in kinds
    assert IssueKind.MISSING_CHECKPOINT in kinds


def test_orphaned_checkpoint_without_task_events_is_detected(tmp_path: Path):
    _, events, checkpoints, controller = make_env(tmp_path)
    orphan = CheckpointRecord(
        task_id="orphan-task",
        active_step_id="step-1",
        active_step_repeatable=True,
    )
    checkpoint_path(checkpoints, orphan.task_id).write_text(
        orphan.model_dump_json(), encoding="utf-8"
    )

    report = controller.reconcile(dry_run=False)

    item = report.tasks[0]
    assert item.task_id == "orphan-task"
    assert item.status is None
    assert item.has_checkpoint is True
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert item.requires_human_reconciliation is True
    assert [issue.kind for issue in item.issues] == [IssueKind.ORPHANED_CHECKPOINT]
    assert report.recorded_event_ids

    attempt = events.list_records()[-1]
    assert attempt.event_type == RECOVERY_ATTEMPT_EVENT
    assert attempt.task_id is None
    assert attempt.payload["task_id"] == "orphan-task"
    # Recording the attempt must not create a malformed task event stream.
    assert controller.reconcile(dry_run=True).tasks[0].task_id == "orphan-task"
    assert list(events.for_task("orphan-task")) == []
    stable = controller.reconcile(dry_run=True)
    assert [issue.kind for issue in stable.tasks[0].issues] == [IssueKind.ORPHANED_CHECKPOINT]


def test_boundary_mismatch_between_checkpoint_and_event_requires_human(tmp_path: Path):
    repo, _, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            active_step_id="step-1",
            active_step_repeatable=True,
        )
    )
    path = checkpoint_path(checkpoints, task.task_id)
    record = CheckpointRecord.model_validate_json(path.read_text(encoding="utf-8"))
    path.write_text(
        record.model_copy(update={"source_event_id": "different-event"}).model_dump_json(),
        encoding="utf-8",
    )

    report = controller.reconcile(dry_run=True)

    item = report.tasks[0]
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert item.auto_recoverable is False
    mismatch = next(issue for issue in item.issues if issue.kind is IssueKind.BOUNDARY_MISMATCH)
    assert mismatch.severity is IssueSeverity.CRITICAL
    assert "source_event_id" in (mismatch.detail or "")


def test_checkpoint_without_canonical_event_is_boundary_mismatch(tmp_path: Path):
    repo, _, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    orphan_document = CheckpointRecord(
        task_id=task.task_id,
        active_step_id="step-1",
        active_step_repeatable=True,
    )
    checkpoint_path(checkpoints, task.task_id).write_text(
        orphan_document.model_dump_json(), encoding="utf-8"
    )

    report = controller.reconcile(dry_run=True)

    item = report.tasks[0]
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    mismatch = next(issue for issue in item.issues if issue.kind is IssueKind.BOUNDARY_MISMATCH)
    assert mismatch.checkpoint_id == orphan_document.checkpoint_id


def test_corrupt_checkpoint_document_requires_human_reconciliation(tmp_path: Path):
    repo, _, checkpoints, controller = make_env(tmp_path)
    task = make_running_task(repo)
    checkpoint_path(checkpoints, task.task_id).write_text("not-json", encoding="utf-8")

    report = controller.reconcile(dry_run=True)

    item = report.tasks[0]
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    kinds = [issue.kind for issue in item.issues]
    assert IssueKind.INVALID_CHECKPOINT in kinds


def test_invalid_task_history_is_reported_not_raised(tmp_path: Path):
    repo, events, _, controller = make_env(tmp_path)
    task = repo.create("objective")
    events.append_event(
        event_type="task.status_changed",
        task_id=task.task_id,
        payload={"from": "created", "to": "completed"},
    )

    report = controller.reconcile(dry_run=True)

    item = report.tasks[0]
    assert item.status is None
    assert item.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert IssueKind.INVALID_EVENT_HISTORY in [issue.kind for issue in item.issues]


def test_clean_task_does_not_emit_recovery_event(tmp_path: Path):
    repo, events, _, controller = make_env(tmp_path)
    task = repo.create("objective")
    task = repo.transition(task.task_id, TaskStatus.ANALYZING, expected_version=task.version)
    task = repo.transition(task.task_id, TaskStatus.PLANNING, expected_version=task.version)
    repo.transition(task.task_id, TaskStatus.READY, expected_version=task.version)
    count_before = len(events.list_records())

    report = controller.reconcile(dry_run=False)

    item = report.tasks[0]
    assert item.action is RecoveryAction.NONE
    assert item.issues == []
    assert report.recorded_event_ids == []
    assert len(events.list_records()) == count_before


def test_path_traversal_task_id_stays_inside_checkpoint_directory(tmp_path: Path):
    repo, _, checkpoints, controller = make_env(tmp_path)
    malicious_id = "../../escape-checkpoint"
    task = make_running_task(repo, task_id=malicious_id)
    checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            active_step_id="step-1",
            active_step_repeatable=True,
        )
    )

    escaped = tmp_path / "escape-checkpoint.json"
    assert not escaped.exists()
    stored = checkpoints.directory / "escape-checkpoint.json"
    assert stored.is_file()
    assert stored.resolve().parent == checkpoints.directory.resolve()

    report = controller.reconcile(dry_run=True)

    item = next(item for item in report.tasks if item.task_id == malicious_id)
    assert item.action is RecoveryAction.RESTART_REPEATABLE
    assert item.requires_human_reconciliation is False


def test_unsafe_and_non_checkpoint_entries_are_ignored(tmp_path: Path):
    _, _, checkpoints, controller = make_env(tmp_path)
    directory = checkpoints.directory
    (directory / ".hidden.json").write_text("garbage", encoding="utf-8")
    (directory / "notes.txt").write_text("garbage", encoding="utf-8")
    (directory / "bad name.json").write_text("garbage", encoding="utf-8")
    (directory / "directory.json").mkdir()

    report = controller.reconcile(dry_run=True)

    assert report.tasks == []
    assert report.issues == []
