"""Partial-result intervention tracking for the autonomy queue.

Terminal-but-imperfect queue outcomes — failed jobs, expired deadlines, jobs
left in ``requires_reconciliation`` after a restart, and completed jobs whose
runner flagged a partial result — are surfaced as durable, operator-visible
intervention records. Scanning is idempotent: one open intervention per job.
Only a named operator can acknowledge or resolve an intervention, and every
state change is auditable in the canonical event stream by the caller.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import JsonlRecordStore

from .queue import DurableAutonomyQueue, QueueJob, QueueJobStatus


class InterventionKind(StrEnum):
    PARTIAL_RESULT = "partial_result"
    REQUIRES_RECONCILIATION = "requires_reconciliation"
    FAILED = "failed"
    EXPIRED = "expired"


class InterventionStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class InterventionRecord(BaseModel):
    """One durable intervention surfaced by the partial-result tracker."""

    model_config = ConfigDict(extra="forbid")

    intervention_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    job_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    kind: InterventionKind
    reason: str = Field(min_length=1, max_length=2_000)
    status: InterventionStatus = InterventionStatus.OPEN
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    operator: str | None = Field(default=None, min_length=1, max_length=128)
    note: str = Field(default="", max_length=10_000)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def classify_job(
    job: QueueJob, *, partial_result_key: str = "partial_result"
) -> InterventionKind | None:
    """Return the intervention kind for a terminal-but-imperfect job, else None."""

    if job.status is QueueJobStatus.REQUIRES_RECONCILIATION:
        return InterventionKind.REQUIRES_RECONCILIATION
    if job.status is QueueJobStatus.FAILED:
        return InterventionKind.FAILED
    if job.status is QueueJobStatus.EXPIRED:
        return InterventionKind.EXPIRED
    if job.status is QueueJobStatus.COMPLETED and isinstance(job.result, dict):
        if job.result.get(partial_result_key):
            return InterventionKind.PARTIAL_RESULT
    return None


class InterventionStore:
    """Durable intervention records with explicit operator decisions."""

    def __init__(self, path: Path) -> None:
        self._records = JsonlRecordStore(path, InterventionRecord)

    @property
    def path(self) -> Path:
        return self._records.path

    def records(self) -> list[InterventionRecord]:
        latest: dict[str, InterventionRecord] = {}
        for record in self._records.list_records():
            latest[record.intervention_id] = record
        return list(latest.values())

    def open_records(self) -> list[InterventionRecord]:
        return [record for record in self.records() if record.status is InterventionStatus.OPEN]

    def scan(
        self,
        queue: DurableAutonomyQueue,
        *,
        partial_result_key: str = "partial_result",
    ) -> list[InterventionRecord]:
        """Open interventions for newly imperfect jobs; idempotent per job."""

        created: list[InterventionRecord] = []
        open_by_job = {
            record.job_id for record in self.records() if record.status is InterventionStatus.OPEN
        }
        for job in queue.current().values():
            kind = classify_job(job, partial_result_key=partial_result_key)
            if kind is None or job.job_id in open_by_job:
                continue
            record = self._records.append(
                InterventionRecord(
                    job_id=job.job_id,
                    task_id=job.task_id,
                    kind=kind,
                    reason=self._reason(job, kind),
                )
            )
            created.append(record)
            open_by_job.add(job.job_id)
        return created

    def acknowledge(
        self, intervention_id: str, *, operator: str, note: str = ""
    ) -> InterventionRecord:
        return self._decide(
            intervention_id, InterventionStatus.ACKNOWLEDGED, operator=operator, note=note
        )

    def resolve(self, intervention_id: str, *, operator: str, note: str = "") -> InterventionRecord:
        return self._decide(
            intervention_id, InterventionStatus.RESOLVED, operator=operator, note=note
        )

    def _decide(
        self, intervention_id: str, status: InterventionStatus, *, operator: str, note: str
    ) -> InterventionRecord:
        if not operator.strip():
            raise ValueError("intervention decisions require a named operator")
        current = next(
            (item for item in self.records() if item.intervention_id == intervention_id), None
        )
        if current is None:
            raise KeyError(intervention_id)
        if current.status is InterventionStatus.RESOLVED:
            raise ValueError("intervention already resolved")
        decided = current.model_copy(
            update={
                "status": status,
                "operator": operator.strip(),
                "note": note,
                "updated_at": datetime.now(UTC),
            }
        )
        return self._records.append(decided)

    @staticmethod
    def _reason(job: QueueJob, kind: InterventionKind) -> str:
        if kind is InterventionKind.PARTIAL_RESULT:
            return "completed job flagged a partial result"
        if kind is InterventionKind.REQUIRES_RECONCILIATION:
            return job.error or "job requires explicit reconciliation"
        if kind is InterventionKind.EXPIRED:
            return job.error or "job missed its deadline"
        return job.error or "job failed"
