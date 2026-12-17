from pathlib import Path

import pytest

from app.autonomy import DurableAutonomyQueue, QueueJobStatus


def test_durable_queue_bounds_and_reconstructs_terminal_state(tmp_path: Path):
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl", max_size=1)
    job = queue.enqueue("task-1", {"objective": "inspect"})
    with pytest.raises(RuntimeError, match="queue is full"):
        queue.enqueue("task-2")
    completed = queue.transition(job.job_id, QueueJobStatus.COMPLETED, result={"ok": True})
    reopened = DurableAutonomyQueue(queue.path, max_size=1)

    assert reopened.current()[job.job_id] == completed
    assert completed.result == {"ok": True}


def test_restart_reconciliation_never_assumes_success(tmp_path: Path):
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl")
    queued = queue.enqueue("task-queued")
    running = queue.enqueue("task-running")
    queue.transition(running.job_id, QueueJobStatus.RUNNING)

    recoveries = DurableAutonomyQueue(queue.path).reconcile_after_restart()
    current = DurableAutonomyQueue(queue.path).current()

    assert {item.job_id for item in recoveries} == {queued.job_id, running.job_id}
    assert current[queued.job_id].status is QueueJobStatus.REQUIRES_RECONCILIATION
    assert current[running.job_id].status is QueueJobStatus.REQUIRES_RECONCILIATION
    assert current[queued.job_id].result is None

    requeued = DurableAutonomyQueue(queue.path).requeue_reconciled(queued.job_id)
    assert requeued.status is QueueJobStatus.QUEUED
