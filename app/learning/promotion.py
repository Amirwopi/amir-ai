"""Evidence-gated validation, promotion, and rollback of learned procedures.

Promotion never happens implicitly. A procedure revision is activated only when
deterministic checks pass against recorded learning evidence, and any detected
procedure conflict additionally requires a named human reviewer. Rollback appends a
new revision that restores an earlier, previously verified ACTIVE revision; history is
never rewritten.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict

from app.memory import MemoryProvenance, ProcedureRevision, ProcedureStatus, ProcedureStore

from .models import LearningEvidence, RegressionReport
from .store import LearningStore


class PromotionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    procedure_id: str
    version: int
    allowed: bool
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    report: RegressionReport | None = None


class LearnedProcedureManager:
    """Validate, promote, and roll back procedures using canonical evidence."""

    def __init__(
        self,
        procedures: ProcedureStore,
        learning: LearningStore,
        *,
        minimum_samples: int = 5,
    ) -> None:
        if minimum_samples < 1:
            raise ValueError("minimum_samples must be at least 1")
        self._procedures = procedures
        self._learning = learning
        self.minimum_samples = minimum_samples

    def validate(
        self,
        procedure_id: str,
        *,
        baseline_evidence: Iterable[LearningEvidence],
        candidate_evidence: Iterable[LearningEvidence],
        verification_refs: Iterable[str],
        reviewer: str | None = None,
    ) -> PromotionDecision:
        inspection = self._procedures.inspect(procedure_id)
        current = inspection.current
        if current is None:
            raise KeyError(f"unknown procedure ID: {procedure_id}")
        baseline = list(baseline_evidence)
        candidate = list(candidate_evidence)
        refs = tuple(ref for ref in verification_refs if ref.strip())

        reasons: list[str] = []
        warnings: list[str] = []
        if current.status in {ProcedureStatus.ACTIVE, ProcedureStatus.DEPRECATED}:
            reasons.append(f"not_promotable_status:{current.status.value}")
        if not current.preconditions:
            reasons.append("missing_preconditions")
        if not current.expected_outcomes:
            reasons.append("missing_expected_outcomes")
        if not refs:
            reasons.append("missing_verification_references")
        if len(baseline) < self.minimum_samples:
            reasons.append("insufficient_baseline_evidence")
        if len(candidate) < self.minimum_samples:
            reasons.append("insufficient_candidate_evidence")
        if any(not item.source_event_ids for item in candidate):
            reasons.append("candidate_evidence_without_source_events")

        report: RegressionReport | None = None
        if len(baseline) >= self.minimum_samples and len(candidate) >= self.minimum_samples:
            report = self._learning.compare(baseline, candidate)
            reasons.extend(f"regression:{reason}" for reason in report.reasons)

        conflicts = [
            conflict
            for conflict in self._procedures.conflicts(procedure_id)
            if conflict.right_revision_id == current.revision_id
        ]
        for conflict in conflicts:
            warnings.append(f"conflict:{conflict.kind.value}")
        if conflicts and not (reviewer and reviewer.strip()):
            reasons.append("conflict_requires_human_review")

        return PromotionDecision(
            procedure_id=procedure_id,
            version=current.version,
            allowed=not reasons,
            reasons=tuple(reasons),
            warnings=tuple(warnings),
            report=report,
        )

    def promote(
        self,
        procedure_id: str,
        *,
        baseline_evidence: Iterable[LearningEvidence],
        candidate_evidence: Iterable[LearningEvidence],
        verification_refs: Iterable[str],
        reviewer: str | None = None,
    ) -> ProcedureRevision:
        baseline = list(baseline_evidence)
        candidate = list(candidate_evidence)
        refs = tuple(ref for ref in verification_refs if ref.strip())
        decision = self.validate(
            procedure_id,
            baseline_evidence=baseline,
            candidate_evidence=candidate,
            verification_refs=refs,
            reviewer=reviewer,
        )
        if not decision.allowed:
            raise ValueError("promotion rejected: " + ", ".join(decision.reasons))
        details: dict[str, object] = {
            "baseline_evidence_ids": sorted(item.evidence_id for item in baseline),
            "candidate_evidence_ids": sorted(item.evidence_id for item in candidate),
            "warnings": list(decision.warnings),
        }
        if decision.report is not None:
            details["success_rate_delta"] = decision.report.success_rate_delta
            details["duration_delta_ratio"] = decision.report.duration_delta_ratio
        if reviewer and reviewer.strip():
            details["reviewer"] = reviewer.strip()
        provenance = MemoryProvenance(
            source_type="learning_promotion",
            source_id=procedure_id,
            method="evidence_gated_promotion",
            verified=True,
            details=details,
        )
        return self._procedures.activate(
            procedure_id, verification_refs=refs, provenance=provenance
        )

    def rollback(
        self,
        procedure_id: str,
        *,
        to_version: int,
        reviewer: str,
        reason: str,
    ) -> ProcedureRevision:
        """Restore an earlier verified ACTIVE revision, recording who and why."""

        if not reviewer.strip():
            raise ValueError("rollback requires a named reviewer")
        if not reason.strip():
            raise ValueError("rollback requires a reason")
        provenance = MemoryProvenance(
            source_type="learning_rollback",
            source_id=procedure_id,
            method="guarded_rollback",
            verified=True,
            details={"reviewer": reviewer.strip(), "reason": reason.strip()},
        )
        return self._procedures.rollback(procedure_id, to_version=to_version, provenance=provenance)
