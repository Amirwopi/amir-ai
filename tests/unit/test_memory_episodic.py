from pathlib import Path

from app.memory import EpisodicMemoryBuilder, MemoryKind, MemoryStore
from app.persistence import EventStore
from app.tasks import TaskRepository, TaskStatus


def test_episodic_memory_is_derived_only_from_completed_verified_task(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    tasks = TaskRepository(events)
    memory = MemoryStore(tmp_path / "memory.jsonl")
    task = tasks.create("inspect workspace", task_id="episode-task")
    task = tasks.transition(task.task_id, TaskStatus.ANALYZING, expected_version=task.version)
    task = tasks.transition(task.task_id, TaskStatus.PLANNING, expected_version=task.version)
    task = tasks.transition(task.task_id, TaskStatus.READY, expected_version=task.version)
    task = tasks.transition(task.task_id, TaskStatus.RUNNING, expected_version=task.version)
    events.append_event(
        event_type="task.step_completed",
        task_id=task.task_id,
        payload={"step_id": "meta"},
    )
    events.append_event(
        event_type="task.verification_recorded",
        task_id=task.task_id,
        payload={"status": "PASS", "rule_id": "final"},
    )
    task = tasks.get(task.task_id)
    task = tasks.transition(task.task_id, TaskStatus.VERIFYING, expected_version=task.version)
    tasks.transition(task.task_id, TaskStatus.COMPLETED, expected_version=task.version)

    builder = EpisodicMemoryBuilder(events, memory)
    first = builder.derive_task(task.task_id)
    second = builder.derive_task(task.task_id)

    assert first is not None
    assert second is not None
    assert first.memory_id == second.memory_id
    assert first.kind is MemoryKind.EPISODIC
    assert first.metadata["completed_step_ids"] == ["meta"]
    assert len(memory.events()) == 1


def test_episodic_builder_skips_failed_or_unverified_histories(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    tasks = TaskRepository(events)
    memory = MemoryStore(tmp_path / "memory.jsonl")
    failed = tasks.create("failed task", task_id="failed-task")
    tasks.transition(failed.task_id, TaskStatus.FAILED, expected_version=failed.version)

    builder = EpisodicMemoryBuilder(events, memory)

    assert builder.derive_task(failed.task_id) is None
    assert memory.current() == {}
