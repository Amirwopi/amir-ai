from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.memory import (
    MemoryKind,
    MemoryProvenance,
    MemoryQuery,
    MemoryStore,
    PrivacyClass,
    WorkingMemory,
)


def provenance() -> MemoryProvenance:
    return MemoryProvenance(source_type="test", source_id="test-1", verified=True)


def test_memory_rebuilds_from_append_only_history_and_exact_query(tmp_path: Path):
    path = tmp_path / "memory.jsonl"
    store = MemoryStore(path)
    event = store.upsert(
        "deploy command",
        kind=MemoryKind.PROCEDURAL,
        provenance=provenance(),
        metadata={"project": "amir", "version": 1},
    )

    reopened = MemoryStore(path)
    hits = reopened.query(MemoryQuery(exact_content="deploy command", metadata={"project": "amir"}))

    assert len(hits) == 1
    assert hits[0].memory.memory_id == event.memory_id
    assert "exact_content" in hits[0].attribution
    assert len(reopened.events()) == 1


def test_delete_is_auditable_tombstone_and_restart_safe(tmp_path: Path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    event = store.upsert("temporary", kind=MemoryKind.FACT, provenance=provenance())

    tombstone = store.delete(event.memory_id, provenance=provenance())
    reopened = MemoryStore(store.path)

    assert tombstone.action.value == "delete"
    assert reopened.current() == {}
    assert len(reopened.events()) == 2


def test_expiration_sensitive_privacy_and_export_redaction(tmp_path: Path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    store.upsert(
        "expired",
        kind=MemoryKind.FACT,
        provenance=provenance(),
        expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    store.upsert(
        "secret",
        kind=MemoryKind.FACT,
        provenance=provenance(),
        privacy=PrivacyClass.SENSITIVE,
    )
    store.upsert("visible", kind=MemoryKind.FACT, provenance=provenance())

    visible = store.query()
    exported = store.export()

    assert [hit.memory.content for hit in visible] == ["visible"]
    assert [event.content for event in exported.records] == ["visible"]
    assert exported.redacted_sensitive == 1
    assert store.purge_expired(provenance=provenance()) == 1
    assert len(store.events()) == 4


def test_working_memory_is_bounded_and_survives_reopen(tmp_path: Path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    working = WorkingMemory(store, max_items=2, session_id="session-1")
    for content in ("one", "two", "three"):
        working.add(content)

    reopened = WorkingMemory(MemoryStore(store.path), max_items=2, session_id="session-1")

    assert [event.content for event in reopened.snapshot()] == ["three", "two"]
    assert len(store.current()) == 2
