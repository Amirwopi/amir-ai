from pathlib import Path

from app.persistence import EventRecord
from app.release import validate_jsonl_migration


def test_jsonl_migration_validates_without_writing_destination(tmp_path: Path):
    source = tmp_path / "source.jsonl"
    destination = tmp_path / "migrated.jsonl"
    source.write_text(
        '{"event_id":"one","event_type":"created"}\n{"event_id":"two","event_type":"updated"}\n',
        encoding="utf-8",
    )

    report = validate_jsonl_migration(source, destination, EventRecord)

    assert report.passed
    assert report.records == 2
    assert not destination.exists()


def test_jsonl_migration_rejects_duplicates_invalid_records_and_existing_destination(
    tmp_path: Path,
):
    source = tmp_path / "source.jsonl"
    destination = tmp_path / "migrated.jsonl"
    source.write_text(
        '{"event_id":"one","event_type":"created"}\n'
        '{"event_id":"one","event_type":"duplicate"}\n'
        '{"event_type":"invalid","unexpected":true}\n',
        encoding="utf-8",
    )
    destination.write_text("existing", encoding="utf-8")

    report = validate_jsonl_migration(source, destination, EventRecord)

    assert not report.passed
    assert {finding.code for finding in report.findings} == {
        "duplicate_record_id",
        "invalid_record",
        "destination_exists",
    }


def test_jsonl_migration_rejects_source_alias(tmp_path: Path):
    source = tmp_path / "source.jsonl"
    source.write_text('{"event_id":"one","event_type":"created"}\n', encoding="utf-8")

    report = validate_jsonl_migration(source, source, EventRecord)

    assert not report.passed
    assert report.findings[0].code == "destination_aliases_source"
