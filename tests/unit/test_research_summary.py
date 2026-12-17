from pathlib import Path

import pytest

from app.research import (
    ClaimReviewStatus,
    ResearchClaim,
    ResearchEvidence,
    ResearchObjective,
    ResearchSource,
    ResearchStore,
    ResearchSummarizer,
)


def make_store(tmp_path: Path) -> tuple[ResearchStore, ResearchObjective, str]:
    store = ResearchStore(tmp_path / "research")
    objective = store.add_objective(ResearchObjective(question="Question"))
    source = store.add_source(
        ResearchSource(
            objective_id=objective.objective_id,
            uri="file:///notes.txt",
            adapter="fixture",
            content_bytes=10,
        )
    )
    evidence = store.add_evidence(
        ResearchEvidence(
            objective_id=objective.objective_id,
            source_id=source.source_id,
            quote="Evidence",
        )
    )
    return store, objective, evidence.evidence_id


def test_summary_requires_citations_and_flags_conflicts(tmp_path: Path):
    store, objective, evidence_id = make_store(tmp_path)
    summarizer = ResearchSummarizer(store)
    claims = [
        ResearchClaim(
            objective_id=objective.objective_id,
            claim_key="status",
            text="Status is active",
            evidence_ids=(evidence_id,),
        ),
        ResearchClaim(
            objective_id=objective.objective_id,
            claim_key="status",
            text="Status is inactive",
            evidence_ids=(evidence_id,),
        ),
    ]

    summary = summarizer.summarize(objective.objective_id, claims)

    assert len(summary.citation_ids) == 2
    assert len(summary.conflicts) == 1
    assert all(claim.status is ClaimReviewStatus.REVIEW_REQUIRED for claim in summary.claims)
    assert len(store.citations(objective.objective_id)) == 2


def test_summary_rejects_orphan_evidence(tmp_path: Path):
    store, objective, _ = make_store(tmp_path)
    claim = ResearchClaim(
        objective_id=objective.objective_id,
        claim_key="missing",
        text="Unsupported",
        evidence_ids=("missing-evidence",),
    )

    with pytest.raises(KeyError):
        ResearchSummarizer(store).summarize(objective.objective_id, [claim])
