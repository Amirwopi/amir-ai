from pathlib import Path

import pytest

from app.autonomy import (
    CoordinationStatus,
    CoordinationStore,
    DurableAutonomyQueue,
    MultiTaskCoordinator,
    QueueJobStatus,
)


def test_coordination_isolates_groups_and_applies_concurrency(tmp_path: Path):
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl")
    groups = CoordinationStore(tmp_path / "groups.jsonl")
    groups.create("group-a", max_concurrent=1)
    groups.create("group-b", max_concurrent=1)
    coordinator = MultiTaskCoordinator(queue, groups)
    first = coordinator.enqueue("task-a1", "group-a")
    second = coordinator.enqueue("task-a2", "group-a")
    other = coordinator.enqueue("task-b1", "group-b")
    queue.transition(first.job_id, QueueJobStatus.RUNNING)

    due = [queue.current()[job_id] for job_id in (first.job_id, second.job_id, other.job_id)]
    selected = coordinator.filter_due(due, group_id="group-a")
    selected_other = coordinator.filter_due(due, group_id="group-b")

    assert selected == []
    assert [job.job_id for job in selected_other] == [other.job_id]
    assert all(job.coordination_group_id == "group-b" for job in selected_other)
    assert second.job_id not in {job.job_id for job in selected_other}


def test_paused_group_is_durable_and_excluded(tmp_path: Path):
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl")
    groups = CoordinationStore(tmp_path / "groups.jsonl")
    groups.create("group-a")
    coordinator = MultiTaskCoordinator(queue, groups)
    job = coordinator.enqueue("task-a", "group-a")
    groups.set_paused("group-a", True)

    assert coordinator.filter_due([job]) == []
    reopened = CoordinationStore(groups.path).get("group-a")
    assert reopened.status is CoordinationStatus.PAUSED


def test_coordination_requires_existing_group(tmp_path: Path):
    coordinator = MultiTaskCoordinator(
        DurableAutonomyQueue(tmp_path / "queue.jsonl"),
        CoordinationStore(tmp_path / "groups.jsonl"),
    )
    with pytest.raises(KeyError):
        coordinator.enqueue("task", "missing")
