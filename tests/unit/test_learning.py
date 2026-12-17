from pathlib import Path

import pytest

from app.learning import (
    LearningEvidence,
    LearningFeedback,
    LearningStore,
    OutcomeLabel,
)


def evidence(task_id: str, outcome: OutcomeLabel, duration: float) -> LearningEvidence:
    return LearningEvidence(
        task_id=task_id,
        objective="test objective",
        outcome=outcome,
        duration_seconds=duration,
        steps_planned=2,
        steps_completed=2 if outcome is OutcomeLabel.SUCCESS else 1,
        tool_calls=2,
        verification_calls=1,
        recovery_count=0,
    )


def test_learning_evidence_metrics_feedback_and_restart(tmp_path: Path):
    store = LearningStore(tmp_path / "learning.jsonl")
    success = store.record(evidence("task-1", OutcomeLabel.SUCCESS, 2.0))
    store.record(evidence("task-2", OutcomeLabel.FAILURE, 4.0))
    store.add_feedback(
        LearningFeedback(
            evidence_id=success.evidence_id,
            score=0.8,
            note="useful",
            source="user",
        )
    )

    reopened = LearningStore(store.evidence_path)
    metrics = reopened.metrics()

    assert metrics.sample_count == 2
    assert metrics.success_rate == 0.5
    assert metrics.failure_rate == 0.5
    assert metrics.average_duration_seconds == 3.0
    assert metrics.average_feedback_score == 0.8


def test_learning_regression_is_a_report_not_an_automatic_change(tmp_path: Path):
    store = LearningStore(tmp_path / "learning.jsonl")
    baseline = [evidence("base-1", OutcomeLabel.SUCCESS, 1.0)]
    candidate = [evidence("candidate-1", OutcomeLabel.FAILURE, 2.0)]

    report = store.compare(baseline, candidate)

    assert report.regressed
    assert "success_rate_decreased" in report.reasons
    assert "failure_rate_increased" in report.reasons
    assert "average_duration_increased" in report.reasons


def test_feedback_requires_known_evidence(tmp_path: Path):
    store = LearningStore(tmp_path / "learning.jsonl")

    with pytest.raises(KeyError):
        store.add_feedback(LearningFeedback(evidence_id="missing", score=0.5, source="user"))
