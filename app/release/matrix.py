"""Report-only installation, upgrade, and rollback validation."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .migration import validate_jsonl_migration


class MatrixFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    path: str | None = None


class MatrixCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    passed: bool
    findings: tuple[MatrixFinding, ...] = ()


class ReleaseMatrixReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    checks: tuple[MatrixCheck, ...]


_VERSION = re.compile(r"^(\d+)(?:\.(\d+))(?:\.(\d+))(?:[-+].*)?$")


def validate_release_matrix(
    root: Path,
    *,
    upgrade_from: Path | None = None,
    rollback_to: Path | None = None,
    migrations: Sequence[tuple[Path, Path, type[BaseModel]]] = (),
) -> ReleaseMatrixReport:
    """Validate local release candidates without installing or changing files.

    ``root`` is the candidate being installed. ``upgrade_from`` is an older
    candidate and ``rollback_to`` is a prior candidate to restore from the
    current candidate. Migration tuples contain source, destination, and the
    record model; the existing migration validator remains report-only.
    """
    checks: list[MatrixCheck] = []
    install_metadata = _metadata_check("install", root)
    checks.append(install_metadata[0])
    target_version = install_metadata[1]

    if upgrade_from is not None:
        checks.append(
            _transition_check(
                "upgrade",
                upgrade_from,
                root,
                target_version=target_version,
                direction="upgrade",
            )
        )

    if rollback_to is not None:
        checks.append(
            _transition_check(
                "rollback",
                root,
                rollback_to,
                target_version=target_version,
                direction="rollback",
            )
        )

    for index, (source, destination, model) in enumerate(migrations, start=1):
        report = validate_jsonl_migration(source, destination, model)
        findings = tuple(
            MatrixFinding(
                code=f"migration_{item.code}",
                message=item.message,
                path=str(source),
            )
            for item in report.findings
        )
        checks.append(
            MatrixCheck(
                name=f"migration_{index}",
                passed=report.passed,
                findings=findings,
            )
        )

    return ReleaseMatrixReport(
        passed=all(check.passed for check in checks),
        checks=tuple(checks),
    )


def _metadata_check(name: str, root: Path) -> tuple[MatrixCheck, str | None]:
    findings: list[MatrixFinding] = []
    pyproject_path = root / "pyproject.toml"
    lock_path = root / "uv.lock"
    project: dict[str, Any] = {}
    lock: dict[str, Any] = {}
    if not pyproject_path.is_file():
        findings.append(
            MatrixFinding(
                code="metadata_missing", message="pyproject.toml is missing", path="pyproject.toml"
            )
        )
    if not lock_path.is_file():
        findings.append(
            MatrixFinding(code="lock_missing", message="uv.lock is missing", path="uv.lock")
        )
    try:
        if pyproject_path.is_file():
            project = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        if lock_path.is_file():
            lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        findings.append(
            MatrixFinding(
                code="metadata_invalid",
                message=f"release metadata cannot be parsed: {type(exc).__name__}",
            )
        )

    project_data = project.get("project", {})
    name_value = str(project_data.get("name", ""))
    version = str(project_data.get("version", ""))
    locked_package = next(
        (item for item in lock.get("package", []) if item.get("name") == name_value),
        None,
    )
    if not name_value or not version:
        findings.append(
            MatrixFinding(
                code="project_metadata_missing",
                message="project name and version are required",
                path="pyproject.toml",
            )
        )
    if locked_package is None or locked_package.get("version") != version:
        findings.append(
            MatrixFinding(
                code="lock_mismatch",
                message="uv.lock does not match project name/version",
                path="uv.lock",
            )
        )

    project_python = "".join(str(project_data.get("requires-python", "")).split())
    lock_python = "".join(str(lock.get("requires-python", "")).split())
    if project_python != lock_python:
        findings.append(
            MatrixFinding(
                code="python_constraint_mismatch",
                message="Python constraints differ between project and lock",
                path="uv.lock",
            )
        )

    declared = {_package_name(item) for item in project_data.get("dependencies", [])}
    declared.update(
        _package_name(item) for item in project_data.get("optional-dependencies", {}).get("dev", [])
    )
    locked_names = {str(item.get("name", "")).lower() for item in lock.get("package", [])}
    missing = sorted(item for item in declared if item and item not in locked_names)
    if missing:
        findings.append(
            MatrixFinding(
                code="offline_dependency_missing",
                message="lock is missing: " + ", ".join(missing),
                path="uv.lock",
            )
        )

    unsupported = sorted(
        str(item.get("name", "unknown"))
        for item in lock.get("package", [])
        if item.get("name") != name_value
        and item.get("source", {}).get("registry") not in {"https://pypi.org/simple"}
    )
    if unsupported:
        findings.append(
            MatrixFinding(
                code="offline_source_unsupported",
                message="non-standard locked sources: " + ", ".join(unsupported),
                path="uv.lock",
            )
        )

    return MatrixCheck(
        name=name,
        passed=not any(item.code != "offline_source_unsupported" for item in findings),
        findings=tuple(findings),
    ), version or None


def _transition_check(
    name: str,
    source: Path,
    target: Path,
    *,
    target_version: str | None,
    direction: str,
) -> MatrixCheck:
    source_check, source_version = _metadata_check(f"{name}_source", source)
    target_check, checked_target_version = _metadata_check(f"{name}_target", target)
    findings = list(source_check.findings) + list(target_check.findings)
    target_version = checked_target_version or target_version
    if source_version is None or target_version is None:
        findings.append(
            MatrixFinding(
                code="version_missing", message=f"{name} requires both candidate versions"
            )
        )
    elif not _version_is_directional(source_version, target_version, direction):
        comparator = "greater than" if direction == "upgrade" else "less than"
        findings.append(
            MatrixFinding(
                code="version_direction_invalid",
                message=f"{name} target version must be {comparator} source version",
            )
        )
    return MatrixCheck(name=name, passed=not findings, findings=tuple(findings))


def _version_is_directional(source: str, target: str, direction: str) -> bool:
    source_parts = _version_parts(source)
    target_parts = _version_parts(target)
    if source_parts is None or target_parts is None:
        return False
    return target_parts > source_parts if direction == "upgrade" else target_parts < source_parts


def _version_parts(value: str) -> tuple[int, int, int] | None:
    match = _VERSION.fullmatch(value)
    return tuple(int(item or 0) for item in match.groups()) if match else None


def _package_name(value: object) -> str:
    return (
        re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", str(value)).group(1).lower()
        if re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)", str(value))
        else ""
    )
