from pathlib import Path

import pytest

from app.persistence import EventStore
from app.tasks import (
    CheckpointRecord,
    CheckpointStore,
    InvalidTransitionError,
    ResumeDecision,
    TaskRepository,
    TaskStatus,
)
from app.tasks.repository import ConcurrentTaskUpdateError, TaskHistoryCorruptionError


def make_repo(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    return TaskRepository(events), events


def test_valid_transitions_emit_events_and_reconstruct_after_restart(tmp_path: Path):
    repo, events = make_repo(tmp_path)
    task = repo.create("inspect project", success_criteria=["report exists"])
    task = repo.transition(task.task_id, TaskStatus.ANALYZING, expected_version=task.version)
    task = repo.transition(task.task_id, TaskStatus.PLANNING, expected_version=task.version)
    task = repo.transition(task.task_id, TaskStatus.READY, expected_version=task.version)

    reopened = TaskRepository(EventStore(tmp_path / "events.jsonl"))
    restored = reopened.get(task.task_id)

    assert restored.status is TaskStatus.READY
    assert restored.version == 4
    assert len(list(events.for_task(task.task_id))) == 4


def test_invalid_transition_is_rejected_without_event(tmp_path: Path):
    repo, events = make_repo(tmp_path)
    task = repo.create("objective")
    with pytest.raises(InvalidTransitionError):
        repo.transition(task.task_id, TaskStatus.COMPLETED)
    assert len(list(events.for_task(task.task_id))) == 1


def test_optimistic_concurrency_rejects_stale_version(tmp_path: Path):
    repo, _ = make_repo(tmp_path)
    task = repo.create("objective")
    repo.transition(task.task_id, TaskStatus.ANALYZING, expected_version=task.version)
    with pytest.raises(ConcurrentTaskUpdateError):
        repo.transition(task.task_id, TaskStatus.PLANNING, expected_version=task.version)


def test_replay_rejects_inconsistent_persisted_transition(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    task = TaskRepository(events).create("objective")
    events.append_event(
        event_type="task.status_changed",
        task_id=task.task_id,
        payload={"from": "created", "to": "completed"},
    )

    with pytest.raises(TaskHistoryCorruptionError):
        TaskRepository(EventStore(tmp_path / "events.jsonl")).get(task.task_id)


def test_checkpoint_persists_and_requires_inspection_after_interruption(tmp_path: Path):
    repo, events = make_repo(tmp_path)
    task = repo.create("run bounded step")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    checkpoint = checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            active_step_id="step-1",
            active_step_repeatable=False,
            pending_step_ids=["step-1", "step-2"],
            completed_outputs={"step-0": "done"},
        )
    )

    reopened = CheckpointStore(tmp_path / "checkpoints", EventStore(tmp_path / "events.jsonl"))
    restored = reopened.load(task.task_id)
    assert restored.checkpoint_id == checkpoint.checkpoint_id
    assert restored.resume_decision() is ResumeDecision.INSPECT_INTERRUPTED
    assert "step-0" in restored.completed_outputs
    assert any(event.event_type == "task.checkpoint_recorded" for event in events.list_records())


def test_repeatable_interrupted_step_can_be_restarted(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoint = CheckpointRecord(
        task_id="task", active_step_id="step", active_step_repeatable=True
    )
    CheckpointStore(tmp_path / "checkpoints", events).save(checkpoint)
    assert checkpoint.resume_decision() is ResumeDecision.RESTART_REPEATABLE
