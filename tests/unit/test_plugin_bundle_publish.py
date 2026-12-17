import warnings
import zipfile
from pathlib import Path

from app.memory import MemoryProvenance
from app.plugins import (
    PluginBundlePublisher,
    PluginBundleTemplate,
    PluginBundleValidator,
    PluginIsolation,
    PluginRevision,
)


def _plugin() -> PluginRevision:
    return PluginRevision(
        plugin_id="calendar",
        version=1,
        name="Calendar",
        description="Read calendar data",
        capabilities=("calendar.read",),
        entrypoint="plugin://calendar@1",
        isolation=PluginIsolation.PROCESS,
        test_refs=("test:calendar",),
        provenance=MemoryProvenance(source_type="test"),
    )


def test_publisher_creates_reproducible_archive_and_verifies_without_extracting(tmp_path: Path):
    root = tmp_path / "bundle"
    PluginBundleTemplate.create(root, _plugin())
    publisher = PluginBundlePublisher()
    first = tmp_path / "calendar-one.zip"
    second = tmp_path / "calendar-two.zip"

    first_report = publisher.publish(root, first)
    second_report = publisher.publish(root, second)

    assert first_report.valid
    assert second_report.valid
    assert first.read_bytes() == second.read_bytes()
    assert first_report.archive_sha256 == second_report.archive_sha256
    assert first_report.manifest_sha256
    assert first_report.entries == tuple(sorted(first_report.entries))
    assert publisher.verify(first).valid
    assert not (tmp_path / "calendar-one").exists()


def test_publisher_rejects_overwrite_and_destination_inside_source(tmp_path: Path):
    root = tmp_path / "bundle"
    PluginBundleTemplate.create(root, _plugin())
    publisher = PluginBundlePublisher()
    archive = tmp_path / "calendar.zip"
    assert publisher.publish(root, archive).valid

    existing = publisher.publish(root, archive)
    nested = publisher.publish(root, root / "nested.zip")

    assert not existing.valid
    assert any(item.code == "archive_exists" for item in existing.findings)
    assert not nested.valid
    assert any(item.code == "archive_destination_inside_source" for item in nested.findings)


def test_archive_verifier_rejects_traversal_and_duplicate_entries(tmp_path: Path):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../escape.txt", "no")
        bundle.writestr("plugin.json", "{}")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            bundle.writestr("plugin.json", "{}")

    report = PluginBundleValidator()
    publisher = PluginBundlePublisher(report)
    result = publisher.verify(archive)

    assert not result.valid
    assert any(item.code == "archive_path_escape" for item in result.findings)
    assert any(item.code == "archive_duplicate_entry" for item in result.findings)
