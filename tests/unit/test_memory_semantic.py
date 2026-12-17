from pathlib import Path

from app.memory import (
    DeterministicHashEmbedder,
    MemoryKind,
    MemoryProvenance,
    MemoryStore,
    SemanticIndex,
)


def test_semantic_index_rebuilds_and_filters_metadata(tmp_path: Path):
    memory = MemoryStore(tmp_path / "memory.jsonl")
    provenance = MemoryProvenance(source_type="test")
    memory.upsert(
        "deploy the service",
        kind=MemoryKind.PROCEDURAL,
        provenance=provenance,
        metadata={"project": "amir"},
    )
    memory.upsert(
        "make tea",
        kind=MemoryKind.FACT,
        provenance=provenance,
        metadata={"project": "home"},
    )
    index_path = tmp_path / "derived" / "semantic.json"
    index = SemanticIndex(memory, index_path, embedder=DeterministicHashEmbedder(dimension=16))

    snapshot = index.rebuild()
    hits = index.query("deploy service", metadata={"project": "amir"}, top_k=1)

    assert len(snapshot.entries) == 2
    assert len(hits) == 1
    assert hits[0].memory.content == "deploy the service"
    assert "embedding" in hits[0].attribution
    assert "metadata" in hits[0].attribution


def test_semantic_index_reopens_and_updates_after_correction_and_delete(tmp_path: Path):
    memory = MemoryStore(tmp_path / "memory.jsonl")
    provenance = MemoryProvenance(source_type="test")
    event = memory.upsert("old phrase", kind=MemoryKind.FACT, provenance=provenance)
    path = tmp_path / "semantic.json"
    SemanticIndex(memory, path).rebuild()

    memory.correct(event.memory_id, content="new phrase", provenance=provenance)
    reopened = SemanticIndex(memory, path)
    updated = reopened.update()

    assert updated.entries[0].record_id != event.record_id
    assert reopened.query("new phrase")[0].memory.content == "new phrase"

    memory.delete(event.memory_id, provenance=provenance)
    reopened.update()
    assert reopened.snapshot().entries == []
