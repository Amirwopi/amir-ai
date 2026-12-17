"""Deterministic bounded scheduler over the durable autonomy queue."""

from __future__ import annotations

from datetime import UTC, datetime

from .queue import DurableAutonomyQueue, QueueJob, QueueJobStatus


class AutonomyScheduler:
    """Select due work and expire overdue work without executing anything."""

    def __init__(self, queue: DurableAutonomyQueue) -> None:
        self.queue = queue

    def due(self, *, now: datetime | None = None, limit: int = 1) -> list[QueueJob]:
        if limit < 1:
            raise ValueError("limit must be positive")
        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        self.expire(now=current_time)
        jobs = [
            job
            for job in self.queue.current().values()
            if job.status is QueueJobStatus.QUEUED
            and (job.not_before is None or job.not_before <= current_time)
            and (job.deadline is None or current_time < job.deadline)
        ]
        jobs.sort(key=lambda job: (job.not_before or job.created_at, job.created_at, job.job_id))
        return jobs[:limit]

    def expire(self, *, now: datetime | None = None) -> list[QueueJob]:
        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        expired: list[QueueJob] = []
        for job in self.queue.current().values():
            if (
                job.status is QueueJobStatus.QUEUED
                and job.deadline is not None
                and current_time >= job.deadline
            ):
                expired.append(
                    self.queue.transition(
                        job.job_id,
                        QueueJobStatus.EXPIRED,
                        error="deadline exceeded before execution",
                    )
                )
        return expired
