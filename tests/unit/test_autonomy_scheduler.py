from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.autonomy import AutonomyScheduler, DurableAutonomyQueue, QueueJobStatus


def test_scheduler_selects_only_due_jobs_in_deterministic_order(tmp_path: Path):
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    future = queue.enqueue("future", not_before=now + timedelta(minutes=5))
    due_late = queue.enqueue("due-late", not_before=now - timedelta(minutes=2))
    due_first = queue.enqueue("due-first", not_before=now - timedelta(minutes=3))

    selected = AutonomyScheduler(queue).due(now=now, limit=2)

    assert [job.job_id for job in selected] == [due_first.job_id, due_late.job_id]
    assert queue.current()[future.job_id].status is QueueJobStatus.QUEUED
    assert all(job.status is QueueJobStatus.QUEUED for job in selected)


def test_scheduler_expires_deadlines_and_persists_terminal_state(tmp_path: Path):
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    expired = queue.enqueue("expired", deadline=now)
    active = queue.enqueue("active", deadline=now + timedelta(minutes=1))

    scheduler = AutonomyScheduler(queue)
    selected = scheduler.due(now=now)
    reopened = DurableAutonomyQueue(queue.path).current()

    assert selected == [reopened[active.job_id]]
    assert reopened[expired.job_id].status is QueueJobStatus.EXPIRED
    assert reopened[expired.job_id].result is None
    assert "deadline" in (reopened[expired.job_id].error or "")


def test_scheduler_rejects_invalid_time_bounds(tmp_path: Path):
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl")
    naive = datetime(2026, 1, 1)
    with pytest.raises(ValueError, match="timezone"):
        queue.enqueue("task", not_before=naive)
    moment = datetime.now(UTC)
    with pytest.raises(ValueError, match="after"):
        queue.enqueue("task", not_before=moment, deadline=moment)
    with pytest.raises(ValueError, match="timezone"):
        AutonomyScheduler(queue).due(now=naive)
