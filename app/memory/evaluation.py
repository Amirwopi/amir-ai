"""Deterministic retrieval evaluation for the derived semantic index.

The evaluation measures how well a configured embedding provider ranks known-
relevant memories for known queries over a fixed corpus. It is pure measure-
and-report: it never mutates stores, never changes ranking behavior, and never
claims model quality beyond the measured corpus. Reports are deterministic for
a fixed corpus, provider, and case set, which makes them suitable for
regression tracking in tests and release preflight.
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .models import MemoryKind, MemoryProvenance, PrivacyClass
from .semantic import SemanticIndex
from .store import MemoryStore


class RetrievalCase(BaseModel):
    """One evaluation query with the exact corpus contents that are relevant."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    relevant: tuple[str, ...] = Field(min_length=1)
    kind: MemoryKind | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class QueryEvaluation(BaseModel):
    """Measured outcome of one evaluation query against the fixed corpus."""

    model_config = ConfigDict(extra="forbid")

    query: str
    relevant_count: int = Field(ge=1)
    retrieved_relevant: int = Field(ge=0)
    first_relevant_rank: int | None = Field(default=None, ge=1)
    reciprocal_rank: float = Field(ge=0.0)
    recall_at_k: float = Field(ge=0.0, le=1.0)
    precision_at_k: float = Field(ge=0.0, le=1.0)
    ndcg_at_k: float = Field(ge=0.0, le=1.0)
    elapsed_ms: float = Field(ge=0.0)


class RetrievalReport(BaseModel):
    """Aggregate, deterministic retrieval-quality report."""

    model_config = ConfigDict(extra="forbid")

    model_id: str
    dimension: int = Field(ge=2)
    corpus_size: int = Field(ge=0)
    query_count: int = Field(ge=1)
    top_k: int = Field(ge=1)
    mean_reciprocal_rank: float = Field(ge=0.0, le=1.0)
    mean_recall_at_k: float = Field(ge=0.0, le=1.0)
    mean_precision_at_k: float = Field(ge=0.0, le=1.0)
    mean_ndcg_at_k: float = Field(ge=0.0, le=1.0)
    queries: list[QueryEvaluation]


def build_evaluation_memory(
    path: Path,
    *,
    documents: list[str],
    provenance: MemoryProvenance | None = None,
    kind: MemoryKind = MemoryKind.FACT,
) -> MemoryStore:
    """Populate a fresh ``MemoryStore`` from an ordered list of documents."""

    store = MemoryStore(path)
    source = provenance or MemoryProvenance(
        source_type="evaluation_corpus",
        source_id="semantic-retrieval-evaluation",
        method="deterministic_dataset",
        verified=True,
    )
    for content in documents:
        store.upsert(content, kind=kind, provenance=source, privacy=PrivacyClass.PRIVATE)
    return store


def evaluate_retrieval(
    index: SemanticIndex,
    cases: list[RetrievalCase],
    *,
    top_k: int = 5,
) -> RetrievalReport:
    """Measure ranking quality of ``index`` for ``cases`` without mutating stores.

    Relevance is decided by exact content membership, so the metric cannot be
    inflated by subjective judgments. Every case runs against the same snapshot
    of the index; the report aggregates MRR, recall@k, precision@k, and NDCG@k
    with per-query detail.
    """

    if not cases:
        raise ValueError("at least one retrieval case is required")
    corpus_size = len(index.snapshot().entries)
    evaluations: list[QueryEvaluation] = []
    for case in cases:
        started = time.perf_counter()
        hits = index.query(
            case.query,
            metadata=case.metadata or None,
            kind=case.kind,
            top_k=top_k,
            include_sensitive=False,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        relevant = set(case.relevant)
        retrieved = [hit.memory.content for hit in hits]
        first_rank: int | None = None
        for position, content in enumerate(retrieved, start=1):
            if content in relevant:
                first_rank = position
                break
        retrieved_relevant = sum(1 for content in retrieved if content in relevant)
        dcg = sum(
            1.0 / _log2(position + 1)
            for position, content in enumerate(retrieved, start=1)
            if content in relevant
        )
        ideal_hits = min(len(relevant), top_k)
        idcg = sum(1.0 / _log2(position + 1) for position in range(1, ideal_hits + 1))
        evaluations.append(
            QueryEvaluation(
                query=case.query,
                relevant_count=len(relevant),
                retrieved_relevant=retrieved_relevant,
                first_relevant_rank=first_rank,
                reciprocal_rank=(1.0 / first_rank) if first_rank is not None else 0.0,
                recall_at_k=retrieved_relevant / len(relevant),
                precision_at_k=retrieved_relevant / top_k,
                ndcg_at_k=dcg / idcg if idcg > 0 else 0.0,
                elapsed_ms=elapsed_ms,
            )
        )
    count = len(evaluations)
    return RetrievalReport(
        model_id=index.embedder.model_id,
        dimension=index.embedder.dimension,
        corpus_size=corpus_size,
        query_count=count,
        top_k=top_k,
        mean_reciprocal_rank=sum(item.reciprocal_rank for item in evaluations) / count,
        mean_recall_at_k=sum(item.recall_at_k for item in evaluations) / count,
        mean_precision_at_k=sum(item.precision_at_k for item in evaluations) / count,
        mean_ndcg_at_k=sum(item.ndcg_at_k for item in evaluations) / count,
        queries=evaluations,
    )


def _log2(value: int) -> float:
    return math.log2(value)


__all__ = [
    "QueryEvaluation",
    "RetrievalCase",
    "RetrievalReport",
    "build_evaluation_memory",
    "evaluate_retrieval",
]
