"""Bounded in-process background job management for the local API."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import EventStore


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BackgroundJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: JobStatus = JobStatus.QUEUED
    result: Any = None
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    finished_at: datetime | None = None


JobRunner = Callable[[str], Awaitable[Any]]


class BackgroundTaskManager:
    """Bounded worker pool with explicit cancellation and shutdown semantics."""

    def __init__(
        self,
        events: EventStore,
        runner: JobRunner,
        *,
        max_queue: int = 100,
        workers: int = 1,
    ) -> None:
        if max_queue < 1:
            raise ValueError("max_queue must be positive")
        if workers < 1:
            raise ValueError("workers must be positive")
        self.events = events
        self.runner = runner
        self.max_queue = max_queue
        self.worker_count = workers
        self._queue: asyncio.Queue[str] = asyncio.Queue(maxsize=max_queue)
        self._jobs: dict[str, BackgroundJob] = {}
        self._workers: list[asyncio.Task[None]] = []
        self._lock = asyncio.Lock()
        self._started = False
        self._stopping = False

    @property
    def running(self) -> bool:
        return self._started and not self._stopping

    async def start(self) -> None:
        async with self._lock:
            if self._started:
                return
            self._stopping = False
            self._started = True
            self._workers = [
                asyncio.create_task(self._worker(index), name=f"amir-api-worker-{index}")
                for index in range(self.worker_count)
            ]

    async def submit(self, job_id: str | None = None) -> BackgroundJob:
        if not self.running:
            raise RuntimeError("background task manager is not running")
        job = BackgroundJob(job_id=job_id or str(uuid.uuid4()))
        async with self._lock:
            if job.job_id in self._jobs:
                raise ValueError(f"job already exists: {job.job_id}")
            if self._queue.full():
                raise RuntimeError("background job queue is full")
            self._jobs[job.job_id] = job
            self._queue.put_nowait(job.job_id)
        self._record("background.job_queued", job)
        return job

    async def get(self, job_id: str) -> BackgroundJob:
        async with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            return job.model_copy(deep=True)

    async def cancel(self, job_id: str) -> BackgroundJob:
        async with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            if job.status in {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}:
                return job.model_copy(deep=True)
            if job.status is JobStatus.RUNNING:
                # The runner remains cooperative; the worker observes cancellation.
                job = job.model_copy(update={"status": JobStatus.CANCELLED})
            else:
                job = job.model_copy(
                    update={"status": JobStatus.CANCELLED, "finished_at": datetime.now(UTC)}
                )
            self._jobs[job_id] = job
        self._record("background.job_cancelled", job)
        return job.model_copy(deep=True)

    async def shutdown(self) -> None:
        async with self._lock:
            if not self._started:
                return
            self._stopping = True
            queued = [job for job in self._jobs.values() if job.status is JobStatus.QUEUED]
            for job in queued:
                cancelled = job.model_copy(
                    update={"status": JobStatus.CANCELLED, "finished_at": datetime.now(UTC)}
                )
                self._jobs[job.job_id] = cancelled
                self._record("background.job_cancelled", cancelled)
            workers = list(self._workers)
        await self._queue.join()
        for worker in workers:
            worker.cancel()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)
        async with self._lock:
            self._workers = []
            self._started = False

    async def _worker(self, worker_id: int) -> None:
        del worker_id
        while True:
            job_id = await self._queue.get()
            try:
                async with self._lock:
                    job = self._jobs.get(job_id)
                    if job is None or job.status is JobStatus.CANCELLED:
                        continue
                    job = job.model_copy(
                        update={"status": JobStatus.RUNNING, "started_at": datetime.now(UTC)}
                    )
                    self._jobs[job_id] = job
                self._record("background.job_started", job)
                try:
                    result = await self.runner(job_id)
                except asyncio.CancelledError:
                    async with self._lock:
                        current = self._jobs[job_id]
                        cancelled = current.model_copy(
                            update={
                                "status": JobStatus.CANCELLED,
                                "finished_at": datetime.now(UTC),
                            }
                        )
                        self._jobs[job_id] = cancelled
                    self._record("background.job_cancelled", cancelled)
                    raise
                except Exception as exc:  # noqa: BLE001 - job boundary records typed failure
                    async with self._lock:
                        current = self._jobs[job_id]
                        failed = current.model_copy(
                            update={
                                "status": JobStatus.FAILED,
                                "error": type(exc).__name__,
                                "finished_at": datetime.now(UTC),
                            }
                        )
                        self._jobs[job_id] = failed
                    self._record("background.job_failed", failed)
                else:
                    async with self._lock:
                        current = self._jobs[job_id]
                        if current.status is JobStatus.CANCELLED:
                            finished = current.model_copy(update={"finished_at": datetime.now(UTC)})
                        else:
                            finished = current.model_copy(
                                update={
                                    "status": JobStatus.COMPLETED,
                                    "result": result,
                                    "finished_at": datetime.now(UTC),
                                }
                            )
                        self._jobs[job_id] = finished
                    self._record(
                        "background.job_cancelled"
                        if finished.status is JobStatus.CANCELLED
                        else "background.job_completed",
                        finished,
                    )
            finally:
                self._queue.task_done()

    def _record(self, event_type: str, job: BackgroundJob) -> None:
        self.events.append_event(
            event_type=event_type,
            provenance="local_api",
            payload={"job": job.model_dump(mode="json")},
        )
