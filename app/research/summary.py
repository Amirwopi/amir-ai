"""Citation-backed deterministic research claims and conflict review."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .models import ResearchCitation
from .store import ResearchStore


class ClaimReviewStatus(StrEnum):
    SUPPORTED = "supported"
    REVIEW_REQUIRED = "review_required"


class ResearchClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    objective_id: str = Field(min_length=1)
    claim_key: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=20_000)
    evidence_ids: tuple[str, ...] = Field(min_length=1)
    status: ClaimReviewStatus = ClaimReviewStatus.SUPPORTED
    metadata: dict[str, Any] = Field(default_factory=dict)


class ClaimConflict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    objective_id: str
    claim_key: str
    claim_ids: tuple[str, ...]
    detail: str
    requires_human_review: bool = True


class ResearchSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    objective_id: str
    claims: tuple[ResearchClaim, ...]
    conflicts: tuple[ClaimConflict, ...] = ()
    citation_ids: tuple[str, ...]


class ResearchSummarizer:
    """Build summaries only from stored evidence and explicit claim inputs."""

    def __init__(self, store: ResearchStore) -> None:
        self.store = store

    def summarize(
        self,
        objective_id: str,
        claims: list[ResearchClaim] | tuple[ResearchClaim, ...],
    ) -> ResearchSummary:
        self.store.objective(objective_id)
        available = {item.evidence_id: item for item in self.store.evidence(objective_id)}
        citations: list[ResearchCitation] = []
        normalized: list[ResearchClaim] = []
        for claim in claims:
            if claim.objective_id != objective_id:
                raise ValueError("claim objective does not match summary objective")
            if not claim.evidence_ids or any(item not in available for item in claim.evidence_ids):
                raise KeyError(f"claim references unknown evidence: {claim.claim_key}")
            for evidence_id in claim.evidence_ids:
                citations.append(
                    self.store.add_citation(
                        ResearchCitation(
                            objective_id=objective_id,
                            evidence_id=evidence_id,
                            label=f"[{len(citations) + 1}]",
                        )
                    )
                )
            normalized.append(claim)
        conflicts = _conflicts(objective_id, normalized)
        if conflicts:
            conflict_keys = {conflict.claim_key for conflict in conflicts}
            normalized = [
                claim.model_copy(update={"status": ClaimReviewStatus.REVIEW_REQUIRED})
                if claim.claim_key in conflict_keys
                else claim
                for claim in normalized
            ]
        return ResearchSummary(
            objective_id=objective_id,
            claims=tuple(normalized),
            conflicts=tuple(conflicts),
            citation_ids=tuple(item.citation_id for item in citations),
        )


def _conflicts(objective_id: str, claims: list[ResearchClaim]) -> list[ClaimConflict]:
    grouped: dict[str, list[ResearchClaim]] = {}
    for claim in claims:
        grouped.setdefault(claim.claim_key, []).append(claim)
    return [
        ClaimConflict(
            objective_id=objective_id,
            claim_key=claim_key,
            claim_ids=tuple(item.claim_id for item in items),
            detail="multiple claims share a key and require human review",
        )
        for claim_key, items in grouped.items()
        if len(items) > 1
    ]
