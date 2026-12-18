from pathlib import Path

import pytest

from app.learning import (
    LearningEvidence,
    LearningStore,
    OutcomeLabel,
    ProposalStatus,
    StrategyAdvisor,
    StrategyArea,
    strategy_for,
)


def make(
    strategy: str | None,
    outcome: OutcomeLabel,
    duration: float = 10.0,
    *,
    area: str = "planning",
    index: int = 0,
) -> LearningEvidence:
    metadata = {"strategies": {area: strategy}} if strategy is not None else {}
    return LearningEvidence(
        task_id=f"task-{strategy}-{index}",
        objective="objective",
        outcome=outcome,
        duration_seconds=duration,
        steps_planned=3,
        steps_completed=3,
        tool_calls=3,
        verification_calls=1,
        recovery_count=0,
        source_event_ids=(f"event-{strategy}-{index}",),
        metadata=metadata,
    )


def fill(store: LearningStore, strategy: str, successes: int, failures: int, duration=10.0):
    for index in range(successes):
        store.record(make(strategy, OutcomeLabel.SUCCESS, duration, index=index))
    for index in range(failures):
        store.record(make(strategy, OutcomeLabel.FAILURE, duration, index=100 + index))


def advisor(tmp_path: Path, **kwargs) -> tuple[LearningStore, StrategyAdvisor]:
    store = LearningStore(tmp_path / "learning.jsonl")
    return store, StrategyAdvisor(store, tmp_path / "proposals.jsonl", **kwargs)


def test_strategy_for_reads_only_well_formed_metadata():
    assert strategy_for(make("plan-a", OutcomeLabel.SUCCESS), StrategyArea.PLANNING) == "plan-a"
    assert strategy_for(make("plan-a", OutcomeLabel.SUCCESS), StrategyArea.TOOL) is None
    assert strategy_for(make(None, OutcomeLabel.SUCCESS), StrategyArea.PLANNING) is None
    malformed = make("x", OutcomeLabel.SUCCESS).model_copy(update={"metadata": {"strategies": 5}})
    assert strategy_for(malformed, StrategyArea.PLANNING) is None


def test_better_candidate_yields_advisory_proposal_without_changing_anything(tmp_path: Path):
    store, advisor_ = advisor(tmp_path)
    fill(store, "plan-v1", successes=5, failures=5)
    fill(store, "plan-v2", successes=9, failures=1)

    created = advisor_.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")

    assert len(created) == 1
    proposal = created[0]
    assert proposal.status is ProposalStatus.PROPOSED
    assert proposal.candidate_strategy == "plan-v2"
    assert "success_rate_improved" in proposal.rationale
    assert proposal.report.regressed is False
    assert len(proposal.baseline_evidence_ids) == 10
    assert len(store.evidence()) == 20  # evidence untouched


def test_proposals_are_idempotent_until_new_evidence_arrives(tmp_path: Path):
    store, advisor_ = advisor(tmp_path)
    fill(store, "plan-v1", 5, 5)
    fill(store, "plan-v2", 9, 1)
    first = advisor_.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")
    assert advisor_.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1") == []

    store.record(make("plan-v2", OutcomeLabel.SUCCESS, index=500))
    second = advisor_.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")

    assert len(first) == 1 and len(second) == 1
    assert first[0].proposal_id != second[0].proposal_id
    assert len(advisor_.proposals()) == 2


def test_no_proposal_for_insufficient_regressed_or_unimproved_candidates(tmp_path: Path):
    store, advisor_ = advisor(tmp_path)
    fill(store, "base", 5, 5)
    fill(store, "tiny", 2, 0)  # too few samples
    fill(store, "worse", 2, 8)  # success rate regressed
    fill(store, "slow", 9, 1, duration=100.0)  # better success but far slower
    fill(store, "same", 5, 5)  # no improvement

    assert advisor_.propose(StrategyArea.PLANNING, baseline_strategy="base") == []
    assert advisor_.propose(StrategyArea.PLANNING, baseline_strategy="missing") == []
    assert advisor_.events() == []


def test_faster_candidate_with_equal_success_is_proposed(tmp_path: Path):
    store, advisor_ = advisor(tmp_path)
    fill(store, "base", 8, 2, duration=10.0)
    fill(store, "fast", 8, 2, duration=5.0)

    (proposal,) = advisor_.propose(StrategyArea.PLANNING, baseline_strategy="base")

    assert proposal.rationale == ("average_duration_reduced",)


def test_areas_are_isolated(tmp_path: Path):
    store, advisor_ = advisor(tmp_path)
    for index in range(5):
        store.record(make("a", OutcomeLabel.FAILURE, area="tool", index=index))
        store.record(make("b", OutcomeLabel.SUCCESS, area="tool", index=index))

    assert advisor_.propose(StrategyArea.PLANNING, baseline_strategy="a") == []
    assert len(advisor_.propose(StrategyArea.TOOL, baseline_strategy="a")) == 1


def test_review_is_explicit_single_and_restart_safe(tmp_path: Path):
    store, advisor_ = advisor(tmp_path)
    fill(store, "plan-v1", 5, 5)
    fill(store, "plan-v2", 9, 1)
    (proposal,) = advisor_.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")

    with pytest.raises(ValueError, match="reviewer"):
        advisor_.review(proposal.proposal_id, approve=True, reviewer="  ")
    with pytest.raises(KeyError):
        advisor_.review("missing", approve=True, reviewer="amir")

    approved = advisor_.review(
        proposal.proposal_id, approve=True, reviewer="amir", note="looks sound"
    )
    assert approved.status is ProposalStatus.APPROVED
    with pytest.raises(ValueError, match="already been reviewed"):
        advisor_.review(proposal.proposal_id, approve=False, reviewer="amir")

    reopened = StrategyAdvisor(store, advisor_.path)
    assert reopened.proposals(ProposalStatus.APPROVED)[0].reviewer == "amir"
    assert reopened.proposals(ProposalStatus.PROPOSED) == []
    assert len(reopened.events()) == 2  # append-only history keeps both records


def test_invalid_thresholds_are_rejected(tmp_path: Path):
    store = LearningStore(tmp_path / "learning.jsonl")
    with pytest.raises(ValueError):
        StrategyAdvisor(store, tmp_path / "p.jsonl", minimum_samples=0)
    with pytest.raises(ValueError):
        StrategyAdvisor(store, tmp_path / "p.jsonl", minimum_success_gain=0.0)
    with pytest.raises(ValueError):
        StrategyAdvisor(store, tmp_path / "p.jsonl", duration_reduction_ratio=1.0)
