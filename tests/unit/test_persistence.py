import json
from pathlib import Path

import pytest

from app.persistence import CorruptEventError, DuplicateRecordError, EventRecord, EventStore


def test_event_store_persists_and_reopens(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    first = EventStore(path)
    event = first.append_event(event_type="task.created", task_id="task-1", payload={"x": 1})

    reopened = EventStore(path)
    records = reopened.list_records()

    assert len(records) == 1
    assert records[0].event_id == event.event_id
    assert records[0].payload == {"x": 1}


def test_incomplete_final_record_is_recovered_without_losing_history(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    store = EventStore(path)
    store.append_event(event_type="first", payload={"ok": True})
    with path.open("ab") as stream:
        stream.write(b'{"event_id":"interrupted"')

    assert [record.event_type for record in store.list_records()] == ["first"]


def test_append_repairs_incomplete_tail_before_new_record(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    store = EventStore(path)
    store.append_event(event_type="first")
    with path.open("ab") as stream:
        stream.write(b'{"event_id":"interrupted"')

    store.append_event(event_type="second")
    assert [record.event_type for record in store.list_records()] == ["first", "second"]


def test_complete_corrupt_record_is_not_silently_discarded(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    store = EventStore(path)
    store.append_event(event_type="first")
    with path.open("a", encoding="utf-8") as stream:
        stream.write("not-json\n")

    with pytest.raises(CorruptEventError):
        store.list_records()


def test_backup_and_validated_restore(tmp_path: Path):
    source = tmp_path / "events.jsonl"
    backup = tmp_path / "backup" / "events.jsonl"
    store = EventStore(source)
    store.append_event(event_type="backup.test", payload={"value": 7})
    store.backup(backup)
    source.write_text("", encoding="utf-8")
    store.restore(backup)

    assert store.list_records()[0].payload["value"] == 7
    assert json.loads(backup.read_text(encoding="utf-8"))["event_type"] == "backup.test"


def test_duplicate_event_ids_are_rejected(tmp_path: Path):
    store = EventStore(tmp_path / "events.jsonl")
    event = EventRecord(event_id="fixed-id", event_type="first")
    store.append(event)
    with pytest.raises(DuplicateRecordError):
        store.append(EventRecord(event_id="fixed-id", event_type="second"))


def test_concurrent_store_instances_preserve_all_appends(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    first = EventStore(path)
    second = EventStore(path)
    first.append_event(event_type="first")
    second.append_event(event_type="second")

    assert [record.event_type for record in first.list_records()] == ["first", "second"]
