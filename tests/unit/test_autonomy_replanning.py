from pathlib import Path

import pytest

from app.autonomy import ReplanStatus, ReplanStore


def test_replanning_is_bounded_evidence_linked_and_non_executing(tmp_path: Path):
    store = ReplanStore(tmp_path / "replans.jsonl", max_attempts=1)
    proposal = store.propose(
        task_id="task-1",
        parent_plan_id="plan-1",
        reason="step failed",
        evidence_ids=("event-1",),
        proposed_plan={"steps": ["retry-read-only"]},
    )

    reopened = ReplanStore(store._records.path, max_attempts=1)
    assert reopened.proposals()[0].status is ReplanStatus.PROPOSED
    assert reopened.proposals()[0].proposed_plan == {"steps": ["retry-read-only"]}
    approved = reopened.decide(proposal.proposal_id, approved=True)

    assert approved.status is ReplanStatus.APPROVED
    assert approved.proposed_plan["steps"] == ["retry-read-only"]
    with pytest.raises(RuntimeError, match="budget exhausted"):
        reopened.propose(
            task_id="task-1",
            parent_plan_id="plan-1",
            reason="again",
            evidence_ids=("event-2",),
            proposed_plan={},
        )


def test_replan_requires_evidence_and_explicit_rejection(tmp_path: Path):
    store = ReplanStore(tmp_path / "replans.jsonl")
    with pytest.raises(ValueError, match="evidence"):
        store.propose(
            task_id="task-1",
            parent_plan_id="plan-1",
            reason="failed",
            evidence_ids=(),
            proposed_plan={},
        )
    proposal = store.propose(
        task_id="task-1",
        parent_plan_id="plan-1",
        reason="failed",
        evidence_ids=("event-1",),
        proposed_plan={},
    )
    rejected = store.decide(proposal.proposal_id, approved=False)
    assert rejected.status is ReplanStatus.REJECTED
