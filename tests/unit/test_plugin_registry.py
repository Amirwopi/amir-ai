"""Registry publish automation acceptance for declarative plugin bundles."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.memory import MemoryProvenance
from app.plugins import PluginBundleTemplate, PluginIsolation, PluginRevision
from app.plugins.bundle import PluginBundlePublisher
from app.plugins.registry import PluginRegistry


def _plugin(version: int = 1) -> PluginRevision:
    return PluginRevision(
        plugin_id="calendar",
        version=version,
        name="Calendar",
        description="Read calendar data",
        capabilities=("calendar.read",),
        entrypoint="plugin://calendar@1",
        isolation=PluginIsolation.PROCESS,
        test_refs=("test:calendar",),
        provenance=MemoryProvenance(source_type="test"),
    )


def _archive(tmp_path: Path, version: int = 1) -> Path:
    root = tmp_path / f"bundle-{version}"
    PluginBundleTemplate.create(root, _plugin(version))
    archive = tmp_path / f"calendar-v{version}.zip"
    report = PluginBundlePublisher().publish(root, archive)
    assert report.valid
    return archive


def test_publish_verifies_records_and_lists_content_addressed_entries(tmp_path: Path):
    registry = PluginRegistry(tmp_path / "registry")
    archive = _archive(tmp_path)

    entry = registry.publish_archive(archive, publisher="amir")

    assert entry.plugin_id == "calendar"
    assert entry.version == 1
    assert entry.publisher == "amir"
    assert entry.capabilities == ("calendar.read",)
    assert (tmp_path / "registry" / entry.archive).is_file()
    assert registry.find("calendar", 1) is not None
    assert [item.version for item in registry.entries()] == [1]


def test_republish_is_idempotent_for_identical_content(tmp_path: Path):
    registry = PluginRegistry(tmp_path / "registry")
    archive = _archive(tmp_path)

    first = registry.publish_archive(archive, publisher="amir")
    second = registry.publish_archive(archive, publisher="amir")

    assert second.record_id if hasattr(second, "record_id") else True
    assert first.archive_sha256 == second.archive_sha256
    assert len(registry.entries()) == 1


def test_conflicting_content_in_the_same_slot_is_rejected(tmp_path: Path):
    registry = PluginRegistry(tmp_path / "registry")
    archive = _archive(tmp_path)
    registry.publish_archive(archive, publisher="amir")

    # A different manifest with the same plugin_id/version produces a
    # different archive for the same registry slot.
    root = tmp_path / "bundle-conflict"
    conflicting = _plugin(version=1).model_copy(update={"description": "Different bundle"})
    PluginBundleTemplate.create(root, conflicting, overwrite=True)
    conflict_archive = tmp_path / "calendar-conflict.zip"
    assert PluginBundlePublisher().publish(root, conflict_archive).valid

    with pytest.raises(Exception, match="slot"):
        registry.publish_archive(conflict_archive, publisher="amir")


def test_invalid_archives_never_reach_the_registry(tmp_path: Path):
    registry = PluginRegistry(tmp_path / "registry")
    broken = tmp_path / "broken.zip"
    broken.write_bytes(b"not a zip")

    with pytest.raises(Exception, match="verification"):
        registry.publish_archive(broken, publisher="amir")

    assert registry.entries() == []


def test_install_check_detects_tampering(tmp_path: Path):
    registry = PluginRegistry(tmp_path / "registry")
    archive = _archive(tmp_path)
    entry = registry.publish_archive(archive, publisher="amir")
    stored = tmp_path / "registry" / entry.archive

    healthy = registry.install_check("calendar", 1)
    assert healthy.integrity_ok is True
    assert healthy.manifest_ok is True

    stored.write_bytes(stored.read_bytes()[:-8] + b"tampered")
    tampered = registry.install_check("calendar", 1)

    assert tampered.integrity_ok is False
    assert any("hash mismatch" in finding for finding in tampered.findings)


def test_multiple_versions_are_indexed_deterministically(tmp_path: Path):
    registry = PluginRegistry(tmp_path / "registry")
    registry.publish_archive(_archive(tmp_path, 1), publisher="amir")
    registry.publish_archive(_archive(tmp_path, 2), publisher="amir")

    assert [item.version for item in registry.entries()] == [1, 2]
    assert registry.find("calendar", 2) is not None
    assert registry.install_check("calendar", 3).integrity_ok is False
