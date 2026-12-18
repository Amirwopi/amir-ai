"""Evidence-driven strategy improvement proposals.

Learning here means measurable, reviewable changes to application-owned strategies
(planning, tool use, recovery, retrieval). Nothing in this module changes runtime
behavior: it compares recorded evidence between named strategies and appends
advisory proposals that require an explicit human review before anyone applies them.
No neural weights are touched.

Evidence selects a strategy per area through ``metadata["strategies"]``, for example
``{"planning": "plan-v2", "retrieval": "hybrid"}``. Comparisons are observational:
they show that a candidate performed better on the recorded evidence, not that the
strategy caused the difference.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import JsonlRecordStore

from .models import LearningEvidence, RegressionReport
from .store import LearningStore

STRATEGIES_METADATA_KEY = "strategies"


class StrategyArea(StrEnum):
    PLANNING = "planning"
    TOOL = "tool"
    RECOVERY = "recovery"
    RETRIEVAL = "retrieval"


class ProposalStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


class StrategyProposal(BaseModel):
    """One immutable proposal record; review appends a new record with the same ID."""

    model_config = ConfigDict(extra="forbid")

    record_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    proposal_id: str = Field(min_length=1)
    area: StrategyArea
    baseline_strategy: str = Field(min_length=1, max_length=256)
    candidate_strategy: str = Field(min_length=1, max_length=256)
    baseline_evidence_ids: tuple[str, ...]
    candidate_evidence_ids: tuple[str, ...]
    report: RegressionReport
    rationale: tuple[str, ...] = Field(min_length=1)
    status: ProposalStatus = ProposalStatus.PROPOSED
    reviewer: str | None = Field(default=None, min_length=1, max_length=128)
    review_note: str = Field(default="", max_length=10_000)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def strategy_for(evidence: LearningEvidence, area: StrategyArea) -> str | None:
    """Return the strategy name recorded for an area, or None if absent or malformed."""

    strategies = evidence.metadata.get(STRATEGIES_METADATA_KEY)
    if not isinstance(strategies, dict):
        return None
    value = strategies.get(area.value)
    if isinstance(value, str) and value.strip():
        return value
    return None


def _proposal_id(
    area: StrategyArea,
    baseline: str,
    candidate: str,
    baseline_ids: Iterable[str],
    candidate_ids: Iterable[str],
) -> str:
    digest = hashlib.sha256()
    for part in (
        area.value,
        baseline,
        candidate,
        ",".join(sorted(baseline_ids)),
        ",".join(sorted(candidate_ids)),
    ):
        digest.update(part.encode("utf-8"))
        digest.update(b"\x00")
    return digest.hexdigest()[:24]


class StrategyAdvisor:
    """Derive and review advisory strategy proposals from canonical learning evidence."""

    def __init__(
        self,
        learning: LearningStore,
        proposals_path: Path,
        *,
        minimum_samples: int = 5,
        minimum_success_gain: float = 0.10,
        duration_reduction_ratio: float = 0.80,
        maximum_duration_ratio: float = 1.25,
    ) -> None:
        if minimum_samples < 1:
            raise ValueError("minimum_samples must be at least 1")
        if not 0.0 < minimum_success_gain <= 1.0:
            raise ValueError("minimum_success_gain must be in (0, 1]")
        if not 0.0 < duration_reduction_ratio < 1.0:
            raise ValueError("duration_reduction_ratio must be in (0, 1)")
        self._learning = learning
        self._records = JsonlRecordStore(proposals_path, StrategyProposal)
        self.minimum_samples = minimum_samples
        self.minimum_success_gain = minimum_success_gain
        self.duration_reduction_ratio = duration_reduction_ratio
        self.maximum_duration_ratio = maximum_duration_ratio

    @property
    def path(self) -> Path:
        return self._records.path

    def events(self) -> list[StrategyProposal]:
        return self._records.list_records()

    def current(self) -> dict[str, StrategyProposal]:
        """Latest record per proposal, in first-seen order."""

        latest: dict[str, StrategyProposal] = {}
        for record in self.events():
            latest[record.proposal_id] = record
        return latest

    def proposals(self, status: ProposalStatus | None = None) -> list[StrategyProposal]:
        items = list(self.current().values())
        return [item for item in items if status is None or item.status is status]

    def propose(
        self,
        area: StrategyArea,
        *,
        baseline_strategy: str,
    ) -> list[StrategyProposal]:
        """Append proposals for candidates that beat the baseline without regressing.

        Idempotent for unchanged evidence: the proposal ID is derived from the strategy
        names and the exact evidence sets, so repeating the analysis adds nothing.
        """

        groups: dict[str, list[LearningEvidence]] = {}
        for item in self._learning.evidence():
            name = strategy_for(item, area)
            if name is not None:
                groups.setdefault(name, []).append(item)

        baseline = groups.get(baseline_strategy, [])
        if len(baseline) < self.minimum_samples:
            return []

        created: list[StrategyProposal] = []
        with self._records.exclusive():
            existing = {record.proposal_id for record in self._records.list_records()}
            for candidate_name in sorted(groups):
                candidate = groups[candidate_name]
                if candidate_name == baseline_strategy or len(candidate) < self.minimum_samples:
                    continue
                report = self._learning.compare(
                    baseline,
                    candidate,
                    maximum_duration_ratio=self.maximum_duration_ratio,
                )
                rationale = self._rationale(report)
                if report.regressed or not rationale:
                    continue
                baseline_ids = tuple(sorted(item.evidence_id for item in baseline))
                candidate_ids = tuple(sorted(item.evidence_id for item in candidate))
                proposal_id = _proposal_id(
                    area, baseline_strategy, candidate_name, baseline_ids, candidate_ids
                )
                if proposal_id in existing:
                    continue
                proposal = StrategyProposal(
                    proposal_id=proposal_id,
                    area=area,
                    baseline_strategy=baseline_strategy,
                    candidate_strategy=candidate_name,
                    baseline_evidence_ids=baseline_ids,
                    candidate_evidence_ids=candidate_ids,
                    report=report,
                    rationale=rationale,
                )
                created.append(self._records.append_unlocked(proposal))
                existing.add(proposal_id)
        return created

    def review(
        self,
        proposal_id: str,
        *,
        approve: bool,
        reviewer: str,
        note: str = "",
    ) -> StrategyProposal:
        """Record an explicit human decision; a proposal can be reviewed only once."""

        if not reviewer.strip():
            raise ValueError("review requires a named reviewer")
        with self._records.exclusive():
            current = None
            for record in self._records.list_records():
                if record.proposal_id == proposal_id:
                    current = record
            if current is None:
                raise KeyError(f"unknown proposal ID: {proposal_id}")
            if current.status is not ProposalStatus.PROPOSED:
                raise ValueError("proposal has already been reviewed")
            reviewed = current.model_copy(
                update={
                    "record_id": str(uuid.uuid4()),
                    "status": ProposalStatus.APPROVED if approve else ProposalStatus.REJECTED,
                    "reviewer": reviewer.strip(),
                    "review_note": note,
                    "created_at": datetime.now(UTC),
                }
            )
            return self._records.append_unlocked(reviewed)

    def _rationale(self, report: RegressionReport) -> tuple[str, ...]:
        reasons: list[str] = []
        if report.success_rate_delta >= self.minimum_success_gain:
            reasons.append("success_rate_improved")
        if (
            report.success_rate_delta >= 0.0
            and report.baseline.average_duration_seconds > 0
            and report.duration_delta_ratio <= self.duration_reduction_ratio
        ):
            reasons.append("average_duration_reduced")
        return tuple(reasons)
