"""Durable bounded autonomy queue with conservative restart reconciliation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import JsonlRecordStore


class QueueJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    REQUIRES_RECONCILIATION = "requires_reconciliation"


class QueueJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    task_id: str = Field(min_length=1)
    status: QueueJobStatus = QueueJobStatus.QUEUED
    payload: dict[str, Any] = Field(default_factory=dict)
    result: Any = None
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    not_before: datetime | None = None
    deadline: datetime | None = None
    coordination_group_id: str | None = Field(default=None, max_length=256)


class QueueRecovery(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: str
    previous_status: QueueJobStatus
    status: QueueJobStatus = QueueJobStatus.REQUIRES_RECONCILIATION
    reason: str


class DurableAutonomyQueue:
    """Append-only queue projection with explicit restart recovery decisions."""

    def __init__(self, path: Path, *, max_size: int = 100) -> None:
        if max_size < 1:
            raise ValueError("max_size must be positive")
        self.max_size = max_size
        self._records = JsonlRecordStore(path, QueueJob)

    @property
    def path(self) -> Path:
        return self._records.path

    def events(self) -> list[QueueJob]:
        return self._records.list_records()

    def current(self) -> dict[str, QueueJob]:
        current: dict[str, QueueJob] = {}
        for job in self.events():
            current[job.job_id] = job
        return current

    def enqueue(
        self,
        task_id: str,
        payload: dict[str, Any] | None = None,
        *,
        not_before: datetime | None = None,
        deadline: datetime | None = None,
        coordination_group_id: str | None = None,
    ) -> QueueJob:
        current = self.current()
        active = [
            job
            for job in current.values()
            if job.status in {QueueJobStatus.QUEUED, QueueJobStatus.RUNNING}
        ]
        if len(active) >= self.max_size:
            raise RuntimeError("autonomy queue is full")
        if not_before is not None and not_before.tzinfo is None:
            raise ValueError("not_before must be timezone-aware")
        if deadline is not None and deadline.tzinfo is None:
            raise ValueError("deadline must be timezone-aware")
        if not_before is not None and deadline is not None and deadline <= not_before:
            raise ValueError("deadline must be after not_before")
        job = QueueJob(
            task_id=task_id,
            payload=payload or {},
            not_before=not_before,
            deadline=deadline,
            coordination_group_id=coordination_group_id,
        )
        return self._records.append(job)

    def transition(
        self,
        job_id: str,
        status: QueueJobStatus,
        *,
        result: Any = None,
        error: str | None = None,
    ) -> QueueJob:
        current = self.current().get(job_id)
        if current is None:
            raise KeyError(job_id)
        if status is QueueJobStatus.COMPLETED and error is not None:
            raise ValueError("completed job cannot carry an error")
        return self._records.append(
            current.model_copy(
                update={
                    "status": status,
                    "result": result,
                    "error": error,
                    "updated_at": datetime.now(UTC),
                }
            )
        )

    def reconcile_after_restart(self) -> list[QueueRecovery]:
        recoveries: list[QueueRecovery] = []
        for job in self.current().values():
            if job.status not in {QueueJobStatus.QUEUED, QueueJobStatus.RUNNING}:
                continue
            recovery = QueueRecovery(
                job_id=job.job_id,
                previous_status=job.status,
                reason="interrupted queue work requires explicit reconciliation",
            )
            recoveries.append(recovery)
            self.transition(
                job.job_id, QueueJobStatus.REQUIRES_RECONCILIATION, error=recovery.reason
            )
        return recoveries

    def requeue_reconciled(self, job_id: str) -> QueueJob:
        current = self.current().get(job_id)
        if current is None:
            raise KeyError(job_id)
        if current.status is not QueueJobStatus.REQUIRES_RECONCILIATION:
            raise ValueError("only reconciled jobs can be requeued")
        return self.transition(job_id, QueueJobStatus.QUEUED, error=None)
