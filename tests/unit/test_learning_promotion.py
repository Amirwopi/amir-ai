from pathlib import Path

import pytest

from app.learning import LearnedProcedureManager, LearningEvidence, LearningStore, OutcomeLabel
from app.memory import MemoryProvenance, ProcedureStatus, ProcedureStore

PROV = MemoryProvenance(source_type="test")


def evidence(prefix: str, successes: int, failures: int, *, sourced: bool = True):
    items = []
    for index in range(successes + failures):
        items.append(
            LearningEvidence(
                task_id=f"{prefix}-{index}",
                objective="deploy",
                outcome=OutcomeLabel.SUCCESS if index < successes else OutcomeLabel.FAILURE,
                duration_seconds=10.0,
                steps_planned=2,
                steps_completed=2,
                tool_calls=2,
                verification_calls=1,
                recovery_count=0,
                source_event_ids=(f"{prefix}-event-{index}",) if sourced else (),
            )
        )
    return items


def setup(tmp_path: Path, *, preconditions=("clean",), outcomes=("healthy",)):
    procedures = ProcedureStore(tmp_path / "procedures.jsonl")
    procedures.create(
        name="Deploy",
        description="Deploy",
        steps=("build", "ship"),
        preconditions=preconditions,
        expected_outcomes=outcomes,
        provenance=PROV,
        procedure_id="deploy",
    )
    manager = LearnedProcedureManager(procedures, LearningStore(tmp_path / "learning.jsonl"))
    return procedures, manager


def test_promotion_requires_every_guard(tmp_path: Path):
    _, manager = setup(tmp_path, preconditions=(), outcomes=())
    decision = manager.validate(
        "deploy",
        baseline_evidence=evidence("b", 2, 1),
        candidate_evidence=evidence("c", 2, 1, sourced=False),
        verification_refs=(" ",),
    )

    assert decision.allowed is False
    assert set(decision.reasons) == {
        "missing_preconditions",
        "missing_expected_outcomes",
        "missing_verification_references",
        "insufficient_baseline_evidence",
        "insufficient_candidate_evidence",
        "candidate_evidence_without_source_events",
    }
    with pytest.raises(ValueError, match="promotion rejected"):
        manager.promote(
            "deploy",
            baseline_evidence=[],
            candidate_evidence=[],
            verification_refs=(),
        )


def test_regression_blocks_promotion(tmp_path: Path):
    procedures, manager = setup(tmp_path)
    decision = manager.validate(
        "deploy",
        baseline_evidence=evidence("b", 9, 1),
        candidate_evidence=evidence("c", 5, 5),
        verification_refs=("verify:1",),
    )

    assert not decision.allowed
    assert "regression:success_rate_decreased" in decision.reasons
    assert procedures.inspect("deploy").current.status is ProcedureStatus.DRAFT


def test_valid_promotion_activates_with_evidence_provenance(tmp_path: Path):
    procedures, manager = setup(tmp_path)
    baseline = evidence("b", 5, 5)
    candidate = evidence("c", 9, 1)

    active = manager.promote(
        "deploy",
        baseline_evidence=baseline,
        candidate_evidence=candidate,
        verification_refs=("verify:1",),
    )

    assert active.status is ProcedureStatus.ACTIVE
    assert active.verification_refs == ("verify:1",)
    assert active.provenance.method == "evidence_gated_promotion"
    assert active.provenance.details["success_rate_delta"] == pytest.approx(0.4)
    assert len(active.provenance.details["candidate_evidence_ids"]) == 10
    assert ProcedureStore(procedures.path).inspect("deploy").current == active
    with pytest.raises(ValueError, match="not_promotable_status:active"):
        manager.promote(
            "deploy",
            baseline_evidence=baseline,
            candidate_evidence=candidate,
            verification_refs=("verify:2",),
        )


def test_conflict_requires_named_reviewer(tmp_path: Path):
    procedures, manager = setup(tmp_path)
    baseline, candidate = evidence("b", 5, 5), evidence("c", 9, 1)
    manager.promote(
        "deploy",
        baseline_evidence=baseline,
        candidate_evidence=candidate,
        verification_refs=("verify:1",),
    )
    procedures.revise("deploy", steps=("build", "test", "ship"), provenance=PROV)

    blocked = manager.validate(
        "deploy",
        baseline_evidence=baseline,
        candidate_evidence=candidate,
        verification_refs=("verify:2",),
    )
    assert "conflict_requires_human_review" in blocked.reasons
    assert "conflict:steps" in blocked.warnings

    promoted = manager.promote(
        "deploy",
        baseline_evidence=baseline,
        candidate_evidence=candidate,
        verification_refs=("verify:2",),
        reviewer="amir",
    )
    assert promoted.provenance.details["reviewer"] == "amir"
    assert promoted.steps == ("build", "test", "ship")


def test_rollback_restores_previous_verified_revision_append_only(tmp_path: Path):
    procedures, manager = setup(tmp_path)
    baseline, candidate = evidence("b", 5, 5), evidence("c", 9, 1)
    v2 = manager.promote(
        "deploy",
        baseline_evidence=baseline,
        candidate_evidence=candidate,
        verification_refs=("verify:1",),
    )
    procedures.revise("deploy", steps=("build", "test", "ship"), provenance=PROV)
    v4 = manager.promote(
        "deploy",
        baseline_evidence=baseline,
        candidate_evidence=candidate,
        verification_refs=("verify:2",),
        reviewer="amir",
    )
    before = len(procedures.events())

    restored = manager.rollback(
        "deploy", to_version=v2.version, reviewer="amir", reason="regression in production"
    )

    assert restored.version == v4.version + 1
    assert restored.status is ProcedureStatus.ACTIVE
    assert restored.steps == ("build", "ship")
    assert restored.verification_refs == ("verify:1",)
    assert restored.metadata["rolled_back_from_version"] == v4.version
    assert restored.metadata["rolled_back_to_version"] == v2.version
    assert restored.provenance.details["reason"] == "regression in production"
    assert len(procedures.events()) == before + 1  # nothing rewritten or removed
    assert ProcedureStore(procedures.path).inspect("deploy").current == restored


def test_rollback_rejects_unsafe_targets(tmp_path: Path):
    procedures, manager = setup(tmp_path)
    draft_version = procedures.inspect("deploy").current.version
    manager.promote(
        "deploy",
        baseline_evidence=evidence("b", 5, 5),
        candidate_evidence=evidence("c", 9, 1),
        verification_refs=("verify:1",),
    )
    current_version = procedures.inspect("deploy").current.version

    with pytest.raises(ValueError, match="reviewer"):
        manager.rollback("deploy", to_version=1, reviewer=" ", reason="x")
    with pytest.raises(ValueError, match="reason"):
        manager.rollback("deploy", to_version=1, reviewer="amir", reason=" ")
    with pytest.raises(ValueError, match="previously ACTIVE"):
        manager.rollback("deploy", to_version=draft_version, reviewer="amir", reason="x")
    with pytest.raises(ValueError, match="earlier version"):
        manager.rollback("deploy", to_version=current_version, reviewer="amir", reason="x")
    with pytest.raises(KeyError):
        manager.rollback("deploy", to_version=99, reviewer="amir", reason="x")
    with pytest.raises(KeyError):
        manager.rollback("missing", to_version=1, reviewer="amir", reason="x")
