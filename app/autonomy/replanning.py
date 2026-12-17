"""Bounded adaptive replanning proposals with no automatic execution."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from app.persistence import JsonlRecordStore


class ReplanStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


class ReplanProposal:
    def __init__(
        self,
        *,
        proposal_id: str | None = None,
        task_id: str,
        parent_plan_id: str,
        reason: str,
        evidence_ids: tuple[str, ...],
        proposed_plan: dict[str, Any],
        attempt: int,
        status: ReplanStatus = ReplanStatus.PROPOSED,
        created_at: datetime | None = None,
    ) -> None:
        self.proposal_id = proposal_id or str(uuid.uuid4())
        self.task_id = task_id
        self.parent_plan_id = parent_plan_id
        self.reason = reason
        self.evidence_ids = evidence_ids
        self.proposed_plan = proposed_plan
        self.attempt = attempt
        self.status = status
        self.created_at = created_at or datetime.now(UTC)

    def model_dump(self, *, mode: str = "python") -> dict[str, Any]:
        del mode
        return {
            "proposal_id": self.proposal_id,
            "task_id": self.task_id,
            "parent_plan_id": self.parent_plan_id,
            "reason": self.reason,
            "evidence_ids": self.evidence_ids,
            "proposed_plan": self.proposed_plan,
            "attempt": self.attempt,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def model_validate(cls, payload: dict[str, Any]) -> ReplanProposal:
        return cls(
            proposal_id=payload["proposal_id"],
            task_id=payload["task_id"],
            parent_plan_id=payload["parent_plan_id"],
            reason=payload["reason"],
            evidence_ids=tuple(payload["evidence_ids"]),
            proposed_plan=payload["proposed_plan"],
            attempt=int(payload["attempt"]),
            status=ReplanStatus(payload["status"]),
            created_at=datetime.fromisoformat(payload["created_at"]),
        )


class ReplanStore:
    """Durable bounded proposal store; approval does not execute a plan."""

    def __init__(self, path: Path, *, max_attempts: int = 2) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.max_attempts = max_attempts
        self._records = JsonlRecordStore(path, _ReplanRecord)

    @property
    def path(self) -> Path:
        return self._records.path

    def proposals(self) -> list[ReplanProposal]:
        latest: dict[str, ReplanProposal] = {}
        for item in self._records.list_records():
            proposal = ReplanProposal.model_validate(item.payload)
            latest[proposal.proposal_id] = proposal
        return list(latest.values())

    def propose(
        self,
        *,
        task_id: str,
        parent_plan_id: str,
        reason: str,
        evidence_ids: tuple[str, ...],
        proposed_plan: dict[str, Any],
    ) -> ReplanProposal:
        existing = [item for item in self.proposals() if item.task_id == task_id]
        if len(existing) >= self.max_attempts:
            raise RuntimeError("replanning budget exhausted")
        if not evidence_ids:
            raise ValueError("replan proposal requires evidence IDs")
        proposal = ReplanProposal(
            task_id=task_id,
            parent_plan_id=parent_plan_id,
            reason=reason,
            evidence_ids=evidence_ids,
            proposed_plan=proposed_plan,
            attempt=len(existing) + 1,
        )
        self._records.append(_ReplanRecord(payload=proposal.model_dump()))
        return proposal

    def decide(self, proposal_id: str, *, approved: bool) -> ReplanProposal:
        current = next((item for item in self.proposals() if item.proposal_id == proposal_id), None)
        if current is None:
            raise KeyError(proposal_id)
        if current.status is not ReplanStatus.PROPOSED:
            raise ValueError("replan proposal already decided")
        decided = ReplanProposal(
            proposal_id=current.proposal_id,
            task_id=current.task_id,
            parent_plan_id=current.parent_plan_id,
            reason=current.reason,
            evidence_ids=current.evidence_ids,
            proposed_plan=current.proposed_plan,
            attempt=current.attempt,
            status=ReplanStatus.APPROVED if approved else ReplanStatus.REJECTED,
            created_at=current.created_at,
        )
        self._records.append(_ReplanRecord(payload=decided.model_dump()))
        return decided


class _ReplanRecord:
    def __init__(self, payload: dict[str, Any], record_id: str | None = None) -> None:
        self.payload = payload
        self.record_id = record_id or str(uuid.uuid4())

    def model_dump(self, *, mode: str = "python") -> dict[str, Any]:
        del mode
        return self.payload

    @classmethod
    def model_validate(cls, payload: dict[str, Any]) -> _ReplanRecord:
        return cls(payload)
