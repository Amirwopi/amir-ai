from pathlib import Path

import pytest

from app.memory import MemoryProvenance
from app.plugins import (
    PluginBundleTemplate,
    PluginBundleValidator,
    PluginIsolation,
    PluginRevision,
    PluginStatus,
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


def test_bundle_template_and_validator_are_non_executing(tmp_path: Path):
    root = tmp_path / "bundle"
    created = PluginBundleTemplate.create(root, _plugin())

    report = PluginBundleValidator().validate(root)

    assert len(created) == 4
    assert report.valid
    assert report.manifest is not None
    assert report.manifest.status is PluginStatus.DRAFT
    assert "plugin.json" in report.files
    assert not (root / "src" / "plugin.py").exists()


def test_bundle_validator_rejects_active_manifest_and_missing_files(tmp_path: Path):
    root = tmp_path / "bundle"
    PluginBundleTemplate.create(root, _plugin().model_copy(update={"status": PluginStatus.ACTIVE}))
    (root / "tests" / "README.md").unlink()

    report = PluginBundleValidator().validate(root)

    assert not report.valid
    assert {item.code for item in report.findings} >= {
        "bundle_file_missing",
        "bundle_requires_draft",
    }


def test_bundle_validator_rejects_symlink_escape_and_template_does_not_overwrite(tmp_path: Path):
    root = tmp_path / "bundle"
    PluginBundleTemplate.create(root, _plugin())
    with pytest.raises(FileExistsError):
        PluginBundleTemplate.create(root, _plugin())

    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    link = root / "src" / "outside.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this host")

    report = PluginBundleValidator().validate(root)

    assert not report.valid
    assert any(item.code == "bundle_link_escape" for item in report.findings)
