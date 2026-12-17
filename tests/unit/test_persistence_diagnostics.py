from pathlib import Path

from app.persistence import EventStore, StoragePathKind, inspect_storage_access


def test_storage_access_report_is_read_only_and_accepts_existing_paths(tmp_path: Path):
    canonical = tmp_path / "events.jsonl"
    backup = tmp_path / "backup.jsonl"
    store = EventStore(canonical)
    store.append_event(event_type="diagnostic.test")
    store.backup(backup)
    before = canonical.read_bytes(), backup.read_bytes()

    report = inspect_storage_access(canonical, backup=backup)

    assert report.passed
    assert [check.kind for check in report.checks] == [
        StoragePathKind.CANONICAL,
        StoragePathKind.BACKUP,
    ]
    assert (canonical.read_bytes(), backup.read_bytes()) == before


def test_storage_access_report_detects_missing_parent_without_creating_it(tmp_path: Path):
    canonical = tmp_path / "missing" / "events.jsonl"

    report = inspect_storage_access(canonical)

    assert not report.passed
    assert report.checks[0].findings == ("parent_missing", "not_writable")
    assert not canonical.parent.exists()


def test_backup_restore_round_trip_preserves_canonical_history(tmp_path: Path):
    canonical = tmp_path / "events.jsonl"
    backup = tmp_path / "backup.jsonl"
    store = EventStore(canonical)
    store.append_event(event_type="before")
    store.backup(backup)
    store.append_event(event_type="after")

    store.restore(backup)

    assert [event.event_type for event in store.list_records()] == ["before"]
    assert [event.event_type for event in EventStore(backup).list_records()] == ["before"]
