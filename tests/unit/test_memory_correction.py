from pathlib import Path

import pytest

from app.memory import MemoryKind, MemoryProvenance, MemoryStore


def test_memory_inspection_and_correction_preserve_auditable_history(tmp_path: Path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    provenance = MemoryProvenance(source_type="test", source_id="correction")
    original = store.upsert(
        "old value",
        kind=MemoryKind.FACT,
        provenance=provenance,
        metadata={"version": 1},
    )

    corrected = store.correct(
        original.memory_id,
        content="corrected value",
        metadata={"version": 2},
        provenance=provenance,
    )
    inspection = MemoryStore(store.path).inspect(original.memory_id)

    assert corrected.memory_id == original.memory_id
    assert inspection.current is not None
    assert inspection.current.content == "corrected value"
    assert inspection.current.metadata == {"version": 2}
    assert inspection.deleted is False
    assert len(inspection.history) == 2
    assert inspection.history[0].content == "old value"


def test_correction_and_inspection_require_existing_memory(tmp_path: Path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    provenance = MemoryProvenance(source_type="test")

    with pytest.raises(KeyError):
        store.correct("missing", content="value", provenance=provenance)
    with pytest.raises(KeyError):
        store.inspect("missing")
