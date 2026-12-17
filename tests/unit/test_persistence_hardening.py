import multiprocessing
from pathlib import Path

import pytest

from app.persistence import CorruptEventError, EventStore


def _crash_during_tail(path_text: str) -> None:
    path = Path(path_text)
    with path.open("ab") as stream:
        stream.write(b'{"event_type":"partial"')
        stream.flush()
    raise SystemExit(17)


def test_stats_reports_valid_records_and_interrupted_tail(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    store = EventStore(path)
    store.append_event(event_type="first")
    process = multiprocessing.Process(target=_crash_during_tail, args=(str(path),))
    process.start()
    process.join(timeout=10)

    assert process.exitcode == 17
    stats = store.stats()
    assert stats.records == 1
    assert stats.corrupt_records == 0
    assert stats.truncated_tail is True
    assert [item.event_type for item in store.list_records()] == ["first"]


def test_append_repairs_valid_unterminated_tail(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    store = EventStore(path)
    store.append_event(event_type="first")
    valid = '{"event_id":"tail","event_type":"tail"}'
    with path.open("ab") as stream:
        stream.write(valid.encode())

    store.append_event(event_type="second")

    assert [item.event_type for item in store.list_records()] == ["first", "tail", "second"]
    assert store.stats().truncated_tail is False


def test_restore_rejects_complete_schema_corruption_and_preserves_source(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    invalid = tmp_path / "invalid.jsonl"
    store = EventStore(path)
    store.append_event(event_type="original")
    invalid.write_text('{"event_type":"invalid","unexpected":true}\n', encoding="utf-8")

    with pytest.raises(CorruptEventError):
        store.restore(invalid)

    assert [item.event_type for item in store.list_records()] == ["original"]


def test_backup_of_empty_store_is_valid_and_restorable(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    backup = tmp_path / "backup.jsonl"
    store = EventStore(path)

    assert store.backup(backup) == backup
    store.restore(backup)

    assert backup.read_text(encoding="utf-8") == ""
    assert store.list_records() == []
