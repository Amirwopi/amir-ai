"""Non-executing plugin bundle templates, validation, and publishing."""

from __future__ import annotations

import hashlib
import json
import stat
import zipfile
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from .models import PluginRevision, PluginStatus
from .sdk import PluginCompatibilityFinding, PluginFindingSeverity


class PluginBundleReport(BaseModel):
    """Report for one plugin bundle directory."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    manifest: PluginRevision | None = None
    files: tuple[str, ...] = ()
    findings: tuple[PluginCompatibilityFinding, ...] = ()


class PluginBundleArchiveReport(BaseModel):
    """Report for a deterministic plugin archive."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    archive: str
    entries: tuple[str, ...] = ()
    manifest: PluginRevision | None = None
    archive_sha256: str | None = None
    manifest_sha256: str | None = None
    findings: tuple[PluginCompatibilityFinding, ...] = ()


class PluginBundleTemplate:
    """Create a documentation/test skeleton without loading plugin code."""

    REQUIRED_FILES = ("plugin.json", "README.md", "src/README.md", "tests/README.md")

    @classmethod
    def create(
        cls, root: Path, plugin: PluginRevision, *, overwrite: bool = False
    ) -> tuple[Path, ...]:
        """Write a non-executable bundle skeleton and return created paths."""
        root.mkdir(parents=True, exist_ok=True)
        paths = tuple(root / relative for relative in cls.REQUIRED_FILES)
        if not overwrite:
            existing = tuple(path for path in paths if path.exists())
            if existing:
                raise FileExistsError(str(existing[0]))
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
        (root / "plugin.json").write_text(
            json.dumps(plugin.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        (root / "README.md").write_text(
            f"# {plugin.name}\n\n{plugin.description}\n\n"
            "This bundle is declarative. The host owns activation, permissions, and execution.\n",
            encoding="utf-8",
        )
        (root / "src" / "README.md").write_text(
            "Entrypoints are logical references only; the host never imports this "
            "directory during validation.\n",
            encoding="utf-8",
        )
        (root / "tests" / "README.md").write_text(
            "Add non-executing compatibility tests referenced by the plugin manifest.\n",
            encoding="utf-8",
        )
        return paths


class PluginBundleValidator:
    """Validate bundle shape and manifest data without importing entrypoints."""

    REQUIRED_FILES = PluginBundleTemplate.REQUIRED_FILES

    def validate(self, root: Path) -> PluginBundleReport:
        findings: list[PluginCompatibilityFinding] = []
        try:
            resolved_root = root.expanduser().resolve(strict=True)
        except (OSError, RuntimeError):
            return PluginBundleReport(
                valid=False,
                findings=(
                    PluginCompatibilityFinding(
                        code="bundle_missing",
                        severity=PluginFindingSeverity.ERROR,
                        message="plugin bundle root is not accessible",
                    ),
                ),
            )
        for relative in self.REQUIRED_FILES:
            if not (resolved_root / relative).is_file():
                findings.append(
                    PluginCompatibilityFinding(
                        code="bundle_file_missing",
                        severity=PluginFindingSeverity.ERROR,
                        message=f"required bundle file is missing: {relative}",
                    )
                )
        findings.extend(_symlink_findings(resolved_root))
        manifest = _read_manifest(resolved_root / "plugin.json", findings)
        if manifest is not None:
            if manifest.status is not PluginStatus.DRAFT:
                findings.append(
                    PluginCompatibilityFinding(
                        code="bundle_requires_draft",
                        severity=PluginFindingSeverity.ERROR,
                        message="packaged manifests must remain DRAFT until host approval",
                    )
                )
            if not manifest.test_refs:
                findings.append(
                    PluginCompatibilityFinding(
                        code="bundle_tests_missing",
                        severity=PluginFindingSeverity.ERROR,
                        message="packaged manifests must declare extension test references",
                    )
                )
        files = tuple(
            sorted(
                str(path.relative_to(resolved_root)).replace("\\", "/")
                for path in resolved_root.rglob("*")
                if path.is_file()
            )
        )
        return PluginBundleReport(
            valid=not any(item.severity is PluginFindingSeverity.ERROR for item in findings),
            manifest=manifest,
            files=files,
            findings=tuple(findings),
        )


class PluginBundlePublisher:
    """Publish and verify deterministic ZIP bundles without executing plugins."""

    REQUIRED_FILES = PluginBundleTemplate.REQUIRED_FILES
    _ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)

    def __init__(self, validator: PluginBundleValidator | None = None) -> None:
        self.validator = validator or PluginBundleValidator()

    def publish(
        self, root: Path, destination: Path, *, overwrite: bool = False
    ) -> PluginBundleArchiveReport:
        """Write a deterministic archive only after a successful bundle validation."""
        source = root.expanduser().resolve(strict=False)
        target = destination.expanduser().resolve(strict=False)
        validation = self.validator.validate(source)
        if not validation.valid:
            return PluginBundleArchiveReport(
                valid=False,
                archive=str(target),
                entries=validation.files,
                manifest=validation.manifest,
                findings=validation.findings,
            )
        if _is_within(target, source):
            return _archive_failure(
                target,
                validation,
                "archive_destination_inside_source",
                "archive destination must not be inside the source bundle",
            )
        if target.exists() and not overwrite:
            return _archive_failure(
                target,
                validation,
                "archive_exists",
                "archive already exists and overwrite is disabled",
            )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            _write_archive(source, target, validation.files)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            return _archive_failure(
                target,
                validation,
                "archive_write_failed",
                f"archive could not be written: {type(exc).__name__}",
            )
        return self.verify(target)

    def verify(self, archive: Path) -> PluginBundleArchiveReport:
        """Inspect an archive's safe paths and manifest without extracting it."""
        target = archive.expanduser().resolve(strict=False)
        findings: list[PluginCompatibilityFinding] = []
        entries: tuple[str, ...] = ()
        manifest: PluginRevision | None = None
        manifest_digest: str | None = None
        archive_digest: str | None = None
        try:
            archive_digest = _sha256_file(target)
            with zipfile.ZipFile(target, "r") as bundle:
                infos = bundle.infolist()
                entries = tuple(info.filename for info in infos)
                findings.extend(_archive_path_findings(infos))
                if len(set(entries)) != len(entries):
                    findings.append(
                        PluginCompatibilityFinding(
                            code="archive_duplicate_entry",
                            severity=PluginFindingSeverity.ERROR,
                            message="archive contains duplicate entry names",
                        )
                    )
                required = set(self.REQUIRED_FILES)
                missing = sorted(required - set(entries))
                for name in missing:
                    findings.append(
                        PluginCompatibilityFinding(
                            code="archive_file_missing",
                            severity=PluginFindingSeverity.ERROR,
                            message=f"required archive file is missing: {name}",
                        )
                    )
                if "plugin.json" in entries:
                    raw_manifest = bundle.read("plugin.json")
                    manifest_digest = hashlib.sha256(raw_manifest).hexdigest()
                    try:
                        manifest = PluginRevision.model_validate(json.loads(raw_manifest))
                    except (
                        UnicodeDecodeError,
                        json.JSONDecodeError,
                        ValidationError,
                        TypeError,
                        ValueError,
                    ) as exc:
                        findings.append(
                            PluginCompatibilityFinding(
                                code="archive_manifest_invalid",
                                severity=PluginFindingSeverity.ERROR,
                                message=f"archive manifest is invalid: {type(exc).__name__}",
                            )
                        )
                    else:
                        if manifest.status is not PluginStatus.DRAFT:
                            findings.append(
                                PluginCompatibilityFinding(
                                    code="archive_requires_draft",
                                    severity=PluginFindingSeverity.ERROR,
                                    message=(
                                        "packaged manifests must remain DRAFT until host approval"
                                    ),
                                )
                            )
                        if not manifest.test_refs:
                            findings.append(
                                PluginCompatibilityFinding(
                                    code="archive_tests_missing",
                                    severity=PluginFindingSeverity.ERROR,
                                    message=(
                                        "packaged manifests must declare extension test references"
                                    ),
                                )
                            )
        except (OSError, zipfile.BadZipFile, ValueError) as exc:
            findings.append(
                PluginCompatibilityFinding(
                    code="archive_invalid",
                    severity=PluginFindingSeverity.ERROR,
                    message=f"plugin archive cannot be inspected: {type(exc).__name__}",
                )
            )
        return PluginBundleArchiveReport(
            valid=not any(item.severity is PluginFindingSeverity.ERROR for item in findings),
            archive=str(target),
            entries=entries,
            manifest=manifest,
            archive_sha256=archive_digest,
            manifest_sha256=manifest_digest,
            findings=tuple(findings),
        )


def _write_archive(source: Path, target: Path, files: tuple[str, ...]) -> None:
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for relative in files:
            path = source / relative
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"bundle file changed during publishing: {relative}")
            info = zipfile.ZipInfo(relative, PluginBundlePublisher._ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            bundle.writestr(info, path.read_bytes())


def _archive_path_findings(
    infos: Iterable[zipfile.ZipInfo],
) -> Iterable[PluginCompatibilityFinding]:
    for info in infos:
        name = info.filename.replace("\\", "/")
        path = Path(name)
        if not name or path.is_absolute() or ".." in path.parts:
            yield PluginCompatibilityFinding(
                code="archive_path_escape",
                severity=PluginFindingSeverity.ERROR,
                message=f"archive entry escapes its root: {info.filename}",
            )
        mode = (info.external_attr >> 16) & 0xFFFF
        if stat.S_ISLNK(mode) or stat.S_ISDIR(mode):
            yield PluginCompatibilityFinding(
                code="archive_non_regular_entry",
                severity=PluginFindingSeverity.ERROR,
                message=f"archive entry is not a regular file: {info.filename}",
            )


def _archive_failure(
    target: Path,
    validation: PluginBundleReport,
    code: str,
    message: str,
) -> PluginBundleArchiveReport:
    return PluginBundleArchiveReport(
        valid=False,
        archive=str(target),
        entries=validation.files,
        manifest=validation.manifest,
        findings=(
            *validation.findings,
            PluginCompatibilityFinding(
                code=code,
                severity=PluginFindingSeverity.ERROR,
                message=message,
            ),
        ),
    )


def _read_manifest(
    path: Path,
    findings: list[PluginCompatibilityFinding],
) -> PluginRevision | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return PluginRevision.model_validate(raw)
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValidationError,
        TypeError,
        ValueError,
    ) as exc:
        findings.append(
            PluginCompatibilityFinding(
                code="manifest_invalid",
                severity=PluginFindingSeverity.ERROR,
                message=f"plugin manifest is invalid: {type(exc).__name__}",
            )
        )
        return None


def _symlink_findings(root: Path) -> Iterable[PluginCompatibilityFinding]:
    for path in root.rglob("*"):
        if not path.is_symlink():
            continue
        try:
            resolved = path.resolve(strict=False)
        except (OSError, RuntimeError):
            yield PluginCompatibilityFinding(
                code="bundle_link_unresolvable",
                severity=PluginFindingSeverity.ERROR,
                message=f"bundle link cannot be resolved: {path.name}",
            )
            continue
        if not _is_within(resolved, root):
            yield PluginCompatibilityFinding(
                code="bundle_link_escape",
                severity=PluginFindingSeverity.ERROR,
                message=f"bundle link escapes bundle root: {path.name}",
            )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_within(path: Path, root: Path) -> bool:
    try:
        return path == root or root in path.parents
    except (OSError, RuntimeError):
        return False
