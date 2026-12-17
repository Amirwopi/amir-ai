from pathlib import Path

import pytest

from app.research import (
    ContentTrust,
    ResearchCitation,
    ResearchEvidence,
    ResearchObjective,
    ResearchSource,
    ResearchStore,
    SourceTrust,
)


def test_research_records_preserve_provenance_and_reopen(tmp_path: Path):
    store = ResearchStore(tmp_path / "research")
    objective = store.add_objective(
        ResearchObjective(question="What changed?", max_sources=2, max_content_bytes=10_000)
    )
    source = store.add_source(
        ResearchSource(
            objective_id=objective.objective_id,
            uri="https://example.test/article",
            title="Article",
            adapter="fixture",
            trust=SourceTrust.MEDIUM,
            content_bytes=100,
        )
    )
    evidence = store.add_evidence(
        ResearchEvidence(
            objective_id=objective.objective_id,
            source_id=source.source_id,
            quote="A verified excerpt.",
            locator="paragraph-1",
            content_trust=ContentTrust.REVIEWED,
        )
    )
    citation = store.add_citation(
        ResearchCitation(
            objective_id=objective.objective_id,
            evidence_id=evidence.evidence_id,
            label="[1]",
        )
    )

    reopened = ResearchStore(store.root)

    assert reopened.sources(objective.objective_id)[0].source_id == source.source_id
    assert reopened.evidence(objective.objective_id)[0].evidence_id == evidence.evidence_id
    assert reopened.citations(objective.objective_id)[0].citation_id == citation.citation_id


def test_research_enforces_size_count_and_unknown_links(tmp_path: Path):
    store = ResearchStore(tmp_path / "research")
    objective = store.add_objective(
        ResearchObjective(question="Bounded", max_sources=1, max_content_bytes=1024)
    )
    source = ResearchSource(
        objective_id=objective.objective_id,
        uri="https://example.test/large",
        adapter="fixture",
        content_bytes=1025,
    )
    with pytest.raises(ValueError, match="content limit"):
        store.add_source(source)

    valid = store.add_source(source.model_copy(update={"content_bytes": 10}))
    with pytest.raises(ValueError, match="source limit"):
        store.add_source(valid.model_copy(update={"source_id": "second"}))
    with pytest.raises(KeyError, match="unknown evidence"):
        store.add_citation(
            ResearchCitation(
                objective_id=objective.objective_id,
                evidence_id="missing",
                label="[1]",
            )
        )
