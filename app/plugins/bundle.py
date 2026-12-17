"""Non-executing plugin bundle templates and validation."""

from __future__ import annotations

import json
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


def _is_within(path: Path, root: Path) -> bool:
    try:
        return path == root or root in path.parents
    except (OSError, RuntimeError):
        return False
