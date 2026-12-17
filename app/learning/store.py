"""Append-only learning evidence, feedback, and deterministic evaluation."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.persistence import JsonlRecordStore

from .models import (
    LearningEvidence,
    LearningFeedback,
    LearningMetrics,
    OutcomeLabel,
    RegressionReport,
)


class LearningStore:
    """Canonical JSONL store; metrics are rebuilt from evidence at read time."""

    def __init__(self, evidence_path: Path, feedback_path: Path | None = None) -> None:
        self._evidence = JsonlRecordStore(evidence_path, LearningEvidence)
        self._feedback = JsonlRecordStore(
            feedback_path or evidence_path.with_name(f"{evidence_path.stem}.feedback.jsonl"),
            LearningFeedback,
        )

    @property
    def evidence_path(self) -> Path:
        return self._evidence.path

    def record(self, evidence: LearningEvidence) -> LearningEvidence:
        return self._evidence.append(evidence)

    def evidence(self) -> list[LearningEvidence]:
        return self._evidence.list_records()

    def add_feedback(self, feedback: LearningFeedback) -> LearningFeedback:
        if not any(item.evidence_id == feedback.evidence_id for item in self.evidence()):
            raise KeyError(f"unknown evidence ID: {feedback.evidence_id}")
        return self._feedback.append(feedback)

    def feedback(self) -> list[LearningFeedback]:
        return self._feedback.list_records()

    def metrics(self, evidence: Iterable[LearningEvidence] | None = None) -> LearningMetrics:
        records = list(evidence if evidence is not None else self.evidence())
        if not records:
            return LearningMetrics(
                sample_count=0,
                success_count=0,
                failure_count=0,
                inconclusive_count=0,
                success_rate=0.0,
                failure_rate=0.0,
                average_duration_seconds=0.0,
                average_steps_completed=0.0,
            )
        feedback_by_evidence = {item.evidence_id: item.score for item in self.feedback()}
        scores = [
            evidence.feedback_score
            if evidence.feedback_score is not None
            else feedback_by_evidence.get(evidence.evidence_id)
            for evidence in records
        ]
        scores = [score for score in scores if score is not None]
        success_count = sum(item.outcome is OutcomeLabel.SUCCESS for item in records)
        failure_count = sum(item.outcome is OutcomeLabel.FAILURE for item in records)
        inconclusive_count = len(records) - success_count - failure_count
        return LearningMetrics(
            sample_count=len(records),
            success_count=success_count,
            failure_count=failure_count,
            inconclusive_count=inconclusive_count,
            success_rate=success_count / len(records),
            failure_rate=failure_count / len(records),
            average_duration_seconds=sum(item.duration_seconds for item in records) / len(records),
            average_steps_completed=sum(item.steps_completed for item in records) / len(records),
            average_feedback_score=sum(scores) / len(scores) if scores else None,
        )

    def compare(
        self,
        baseline: Iterable[LearningEvidence],
        candidate: Iterable[LearningEvidence],
        *,
        minimum_success_rate_delta: float = 0.05,
        maximum_duration_ratio: float = 1.25,
    ) -> RegressionReport:
        baseline_metrics = self.metrics(baseline)
        candidate_metrics = self.metrics(candidate)
        success_delta = candidate_metrics.success_rate - baseline_metrics.success_rate
        failure_delta = candidate_metrics.failure_rate - baseline_metrics.failure_rate
        if baseline_metrics.average_duration_seconds == 0:
            duration_ratio = 0.0
        else:
            duration_ratio = (
                candidate_metrics.average_duration_seconds
                / baseline_metrics.average_duration_seconds
            )
        reasons: list[str] = []
        if success_delta < -minimum_success_rate_delta:
            reasons.append("success_rate_decreased")
        if failure_delta > minimum_success_rate_delta:
            reasons.append("failure_rate_increased")
        if duration_ratio > maximum_duration_ratio:
            reasons.append("average_duration_increased")
        return RegressionReport(
            regressed=bool(reasons),
            reasons=tuple(reasons),
            baseline=baseline_metrics,
            candidate=candidate_metrics,
            success_rate_delta=success_delta,
            failure_rate_delta=failure_delta,
            duration_delta_ratio=duration_ratio,
        )


def evidence_from_mapping(payload: dict[str, Any]) -> LearningEvidence:
    """Strict typed boundary for adapters that derive evidence from task history."""

    return LearningEvidence.model_validate(payload)
