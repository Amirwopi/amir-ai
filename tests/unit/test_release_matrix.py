from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.release import validate_release_matrix


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    event_type: str


def _candidate(root: Path, version: str, *, dependencies: str = "") -> Path:
    root.mkdir()
    (root / "pyproject.toml").write_text(
        "[project]\n"
        'name = "amir-ai"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.11,<3.14"\n'
        f"{dependencies}",
        encoding="utf-8",
    )
    (root / "uv.lock").write_text(
        'requires-python = ">=3.11, <3.14"\n'
        "[[package]]\n"
        'name = "amir-ai"\n'
        f'version = "{version}"\n',
        encoding="utf-8",
    )
    return root


def test_release_matrix_validates_install_upgrade_rollback_and_migration_without_writing(
    tmp_path: Path,
):
    old = _candidate(tmp_path / "old", "0.1.0")
    current = _candidate(tmp_path / "current", "0.2.0")
    rollback = _candidate(tmp_path / "rollback", "0.1.0")
    source = tmp_path / "events.jsonl"
    destination = tmp_path / "migrated.jsonl"
    source.write_text(
        '{"event_id":"one","event_type":"created"}\n',
        encoding="utf-8",
    )

    report = validate_release_matrix(
        current,
        upgrade_from=old,
        rollback_to=rollback,
        migrations=((source, destination, Record),),
    )

    assert report.passed
    assert [check.name for check in report.checks] == [
        "install",
        "upgrade",
        "rollback",
        "migration_1",
    ]
    assert not destination.exists()


def test_release_matrix_rejects_invalid_transitions_and_offline_dependency_gaps(tmp_path: Path):
    current = _candidate(
        tmp_path / "current", "0.2.0", dependencies='dependencies = ["missing>=1"]\n'
    )
    newer = _candidate(tmp_path / "newer", "0.3.0")
    newer_rollback_target = _candidate(tmp_path / "newer-rollback", "0.3.0")

    report = validate_release_matrix(
        current,
        upgrade_from=newer,
        rollback_to=newer_rollback_target,
    )

    assert not report.passed
    assert any(item.code == "offline_dependency_missing" for item in report.checks[0].findings)
    assert any(item.code == "version_direction_invalid" for item in report.checks[1].findings)
    assert any(item.code == "version_direction_invalid" for item in report.checks[2].findings)


def test_release_matrix_rejects_corrupt_candidate_metadata(tmp_path: Path):
    candidate = tmp_path / "broken"
    candidate.mkdir()
    (candidate / "pyproject.toml").write_text("not = [valid", encoding="utf-8")
    (candidate / "uv.lock").write_text("", encoding="utf-8")

    report = validate_release_matrix(candidate)

    assert not report.passed
    assert any(item.code == "metadata_invalid" for item in report.checks[0].findings)
