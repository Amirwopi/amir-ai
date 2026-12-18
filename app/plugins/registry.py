"""Deterministic plugin registry with reproducible publish automation.

The registry is an append-only, content-addressed index over verified plugin
archives. ``PluginBundlePublisher`` produces deterministic ZIP bundles; this
module automates the remaining publishing workflow against a registry root:
verify-then-publish, hash-recorded index entries, idempotent republishing,
tamper detection at install-check time, and deterministic listing. The
registry root is a plain directory so it can live on a synced or externally
mounted volume without changing this code; no remote protocol is required and
no bundle is ever executed.
"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .bundle import PluginBundlePublisher, _sha256_file
from .models import PluginRevision


class RegistryEntry(BaseModel):
    """One immutable index record for a published plugin archive."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plugin_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    revision_id: str = Field(min_length=1)
    archive: str = Field(min_length=1)
    archive_sha256: str = Field(min_length=64, max_length=64)
    manifest_sha256: str = Field(min_length=64, max_length=64)
    capabilities: tuple[str, ...] = Field(min_length=1)
    permissions: tuple[str, ...] = ()
    publisher: str = Field(min_length=1, max_length=128)
    published_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RegistryCheckReport(BaseModel):
    """Install-check outcome for one registry archive."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plugin_id: str
    version: int
    archive: str
    integrity_ok: bool
    manifest_ok: bool
    archive_sha256: str | None = None
    findings: tuple[str, ...] = ()


class RegistryPublishError(RuntimeError):
    """The archive cannot be published into the registry."""


class PluginRegistry:
    """Append-only, content-addressed registry over verified plugin bundles."""

    ARCHIVES_DIR = "archives"
    INDEX_FILE = "index.jsonl"

    def __init__(self, root: Path, *, publisher: PluginBundlePublisher | None = None) -> None:
        self.root = root.expanduser().resolve(strict=False)
        self.publisher = publisher or PluginBundlePublisher()
        self.archives_dir = self.root / self.ARCHIVES_DIR
        self.index_path = self.root / self.INDEX_FILE

    def publish_archive(self, archive: Path, *, publisher: str) -> RegistryEntry:
        """Verify an archive, then record it content-addressed and idempotent."""

        if not publisher.strip():
            raise RegistryPublishError("publishing requires a named publisher")
        report = self.publisher.verify(archive)
        if not report.valid or report.manifest is None or report.archive_sha256 is None:
            findings = ", ".join(finding.code for finding in report.findings) or "unverified"
            raise RegistryPublishError(f"archive failed verification: {findings}")
        manifest: PluginRevision = report.manifest
        target_name = f"{manifest.plugin_id}-v{manifest.version}.zip"
        target = self.archives_dir / target_name
        if target.exists():
            existing_sha = _sha256_file(target)
            if existing_sha != report.archive_sha256:
                raise RegistryPublishError(
                    "a different archive already occupies this registry slot: "
                    f"{target_name} ({existing_sha})"
                )
            entry = self._find(manifest.plugin_id, manifest.version)
            if entry is not None:
                return entry  # idempotent republish of identical content
        else:
            self.archives_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(archive, target)
        entry = RegistryEntry(
            plugin_id=manifest.plugin_id,
            name=manifest.name,
            version=manifest.version,
            revision_id=manifest.revision_id,
            archive=f"{self.ARCHIVES_DIR}/{target_name}",
            archive_sha256=report.archive_sha256,
            manifest_sha256=report.manifest_sha256 or "",
            capabilities=manifest.capabilities,
            permissions=tuple(permission.value for permission in manifest.permissions),
            publisher=publisher.strip(),
        )
        return self._append(entry)

    def entries(self) -> list[RegistryEntry]:
        """Latest index record per (plugin_id, version), in first-seen order."""

        latest: dict[tuple[str, int], RegistryEntry] = {}
        for entry in self._index_records():
            latest[(entry.plugin_id, entry.version)] = entry
        return list(latest.values())

    def find(self, plugin_id: str, version: int) -> RegistryEntry | None:
        return self._find(plugin_id, version)

    def install_check(self, plugin_id: str, version: int) -> RegistryCheckReport:
        """Verify a registry archive's integrity and manifest without extracting it."""

        entry = self._find(plugin_id, version)
        if entry is None:
            return RegistryCheckReport(
                plugin_id=plugin_id,
                version=version,
                archive="",
                integrity_ok=False,
                manifest_ok=False,
                findings=("registry entry not found",),
            )
        archive_path = self.root / entry.archive
        findings: list[str] = []
        if not archive_path.is_file():
            findings.append("archive file missing from registry")
            return RegistryCheckReport(
                plugin_id=plugin_id,
                version=version,
                archive=entry.archive,
                integrity_ok=False,
                manifest_ok=False,
                findings=tuple(findings),
            )
        current_sha = _sha256_file(archive_path)
        integrity_ok = current_sha == entry.archive_sha256
        if not integrity_ok:
            findings.append(
                f"archive hash mismatch: recorded {entry.archive_sha256}, found {current_sha}"
            )
        report = self.publisher.verify(archive_path)
        manifest_ok = report.valid and report.manifest is not None
        if not manifest_ok:
            findings.append("archive manifest failed verification")
        return RegistryCheckReport(
            plugin_id=plugin_id,
            version=version,
            archive=entry.archive,
            integrity_ok=integrity_ok,
            manifest_ok=manifest_ok,
            archive_sha256=current_sha,
            findings=tuple(findings),
        )

    def _find(self, plugin_id: str, version: int) -> RegistryEntry | None:
        return next(
            (
                entry
                for entry in self.entries()
                if entry.plugin_id == plugin_id and entry.version == version
            ),
            None,
        )

    def _index_records(self) -> list[RegistryEntry]:
        from app.persistence import JsonlRecordStore

        store = JsonlRecordStore(self.index_path, RegistryEntry)
        return store.list_records()

    def _append(self, entry: RegistryEntry) -> RegistryEntry:
        from app.persistence import JsonlRecordStore

        store = JsonlRecordStore(self.index_path, RegistryEntry)
        return store.append(entry)
