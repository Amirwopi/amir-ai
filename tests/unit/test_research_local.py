from pathlib import Path

import pytest

from app.research import (
    ContentTrust,
    LocalResearchAdapter,
    LocalSearchLimits,
    ResearchObjective,
    ResearchStore,
)


def test_local_research_search_is_bounded_and_untrusted(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "notes.txt").write_text("safe note\nneedle appears here\n", encoding="utf-8")
    (root / "other.txt").write_text("needle again\n", encoding="utf-8")
    store = ResearchStore(tmp_path / "research")
    objective = store.add_objective(ResearchObjective(question="Find needle", max_sources=10))
    adapter = LocalResearchAdapter(
        store,
        [root],
        limits=LocalSearchLimits(max_files=10, max_matches=1),
    )

    evidence = adapter.search(objective, "needle")

    assert len(evidence) == 1
    assert evidence[0].content_trust is ContentTrust.UNTRUSTED
    assert evidence[0].locator.startswith("line:")
    assert store.sources(objective.objective_id)[0].adapter == "local"


def test_local_search_rejects_blank_query_and_requires_root(tmp_path: Path):
    store = ResearchStore(tmp_path / "research")
    objective = store.add_objective(ResearchObjective(question="Search"))
    with pytest.raises(ValueError, match="allowed root"):
        LocalResearchAdapter(store, [])
    adapter = LocalResearchAdapter(store, [tmp_path])
    with pytest.raises(ValueError, match="query"):
        adapter.search(objective, " ")
