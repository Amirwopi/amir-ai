"""Deterministic evaluation-corpus acceptance for the semantic retrieval index."""

from __future__ import annotations

from pathlib import Path

from app.memory.evaluation import (
    RetrievalCase,
    build_evaluation_memory,
    evaluate_retrieval,
)
from app.memory.semantic import SemanticIndex

#: Fixed, token-clustered corpus: each topic owns distinctive tokens so the
#: dependency-free hash baseline can rank exact-topic memories above others.
DOCUMENTS: list[str] = [
    "amir prefers dark roast coffee every morning",
    "the deployment server runs ubuntu twenty four four",
    "weekly planning happens every sunday evening",
    "the backup schedule runs nightly at two am",
    "garden tomatoes need watering every second day",
    "the thermostat stays at twenty two degrees",
    "conference travel requires booking three weeks early",
    "the warranty for the laptop expires next march",
    "family dinner reservations use the riverside bistro",
    "the project retrospective template lives in the wiki",
    "morning jogs follow the canal route twice weekly",
    "the pharmacy prescription pickup happens on fridays",
]

CASES: list[RetrievalCase] = [
    RetrievalCase(
        query="when do backups run at night",
        relevant=("the backup schedule runs nightly at two am",),
    ),
    RetrievalCase(
        query="coffee preference in the morning",
        relevant=("amir prefers dark roast coffee every morning",),
    ),
    RetrievalCase(
        query="weekly planning schedule",
        relevant=("weekly planning happens every sunday evening",),
    ),
    RetrievalCase(
        query="laptop warranty expiry date",
        relevant=("the warranty for the laptop expires next march",),
    ),
    RetrievalCase(
        query="jogging route frequency",
        relevant=("morning jogs follow the canal route twice weekly",),
    ),
]


def _index(tmp_path: Path) -> SemanticIndex:
    memory = build_evaluation_memory(tmp_path / "memory.jsonl", documents=DOCUMENTS)
    return SemanticIndex(memory, tmp_path / "semantic-index.json")


def test_evaluation_measures_ranking_without_mutating_the_corpus(tmp_path: Path):
    index = _index(tmp_path)
    before = index.snapshot().entries

    report = evaluate_retrieval(index, CASES, top_k=5)

    assert report.model_id == "hash-v1"
    assert report.corpus_size == len(DOCUMENTS)
    assert report.query_count == len(CASES)
    assert report.top_k == 5
    assert len(report.queries) == len(CASES)
    assert index.snapshot().entries == before, "evaluation must not mutate the index"


def test_lexical_baseline_retrieves_exact_topics_within_top_k(tmp_path: Path):
    report = evaluate_retrieval(_index(tmp_path), CASES, top_k=5)

    # The dependency-free hash baseline is explicitly not a quality semantic
    # model; the honest acceptance is full recall@5 with relevant documents
    # ranked above the middle of the corpus on average.
    assert report.mean_recall_at_k == 1.0
    assert report.mean_reciprocal_rank >= 0.5
    assert report.mean_ndcg_at_k >= 0.4
    assert all(query.first_relevant_rank is not None for query in report.queries)


def test_report_is_deterministic_for_fixed_corpus_and_cases(tmp_path: Path):
    first = evaluate_retrieval(_index(tmp_path), CASES, top_k=5)
    second = evaluate_retrieval(_index(tmp_path), CASES, top_k=5)

    def metrics(report):
        return [
            (
                query.query,
                query.first_relevant_rank,
                query.reciprocal_rank,
                query.recall_at_k,
                query.precision_at_k,
                query.ndcg_at_k,
            )
            for query in report.queries
        ]

    assert metrics(first) == metrics(second)
    assert (
        first.mean_reciprocal_rank,
        first.mean_recall_at_k,
        first.mean_precision_at_k,
        first.mean_ndcg_at_k,
    ) == (
        second.mean_reciprocal_rank,
        second.mean_recall_at_k,
        second.mean_precision_at_k,
        second.mean_ndcg_at_k,
    )


def test_off_topic_query_scores_below_on_topic_queries(tmp_path: Path):
    index = _index(tmp_path)
    on_topic = evaluate_retrieval(index, CASES, top_k=5)
    off_topic = evaluate_retrieval(
        index,
        [RetrievalCase(query="quantum chromatography zeppelin", relevant=(DOCUMENTS[0],))],
        top_k=5,
    )

    assert off_topic.mean_ndcg_at_k < on_topic.mean_ndcg_at_k
    assert off_topic.queries[0].precision_at_k < on_topic.mean_precision_at_k


def test_kind_and_metadata_filters_narrow_the_evaluated_corpus(tmp_path: Path):
    from app.memory.models import MemoryKind, MemoryProvenance, PrivacyClass

    memory = build_evaluation_memory(tmp_path / "memory.jsonl", documents=DOCUMENTS[:2])
    provenance = MemoryProvenance(source_type="evaluation_corpus", verified=True)
    memory.upsert(
        DOCUMENTS[2],
        kind=MemoryKind.EPISODIC,
        provenance=provenance,
        privacy=PrivacyClass.PRIVATE,
    )
    index = SemanticIndex(memory, tmp_path / "semantic-index.json")

    report = evaluate_retrieval(
        index,
        [
            RetrievalCase(
                query="weekly planning schedule",
                relevant=(DOCUMENTS[2],),
                kind=MemoryKind.EPISODIC,
            )
        ],
        top_k=2,
    )

    assert report.queries[0].first_relevant_rank == 1
    assert report.queries[0].retrieved_relevant == 1
