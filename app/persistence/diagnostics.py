"""Report-only filesystem access checks for canonical persistence paths."""

from __future__ import annotations

import os
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class StoragePathKind(StrEnum):
    CANONICAL = "canonical"
    BACKUP = "backup"


class StoragePathCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    kind: StoragePathKind
    exists: bool
    is_file: bool
    parent_exists: bool
    readable: bool
    writable: bool
    available: bool
    findings: tuple[str, ...] = ()


class StorageAccessReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    checks: tuple[StoragePathCheck, ...] = ()


def inspect_storage_access(
    canonical: Path,
    *,
    backup: Path | None = None,
) -> StorageAccessReport:
    """Inspect persistence paths without creating, changing, or locking files."""
    paths = [(canonical, StoragePathKind.CANONICAL)]
    if backup is not None:
        paths.append((backup, StoragePathKind.BACKUP))

    checks = tuple(_check_path(path, kind) for path, kind in paths)
    return StorageAccessReport(
        passed=all(check.available for check in checks),
        checks=checks,
    )


def _check_path(path: Path, kind: StoragePathKind) -> StoragePathCheck:
    exists = path.exists()
    is_file = path.is_file() if exists else False
    parent_exists = path.parent.is_dir()
    readable = exists and is_file and os.access(path, os.R_OK)
    writable = (exists and is_file and os.access(path, os.W_OK)) or (
        not exists and parent_exists and os.access(path.parent, os.W_OK)
    )
    findings: list[str] = []
    if not parent_exists:
        findings.append("parent_missing")
    if exists and not is_file:
        findings.append("not_a_file")
    if exists and not readable:
        findings.append("not_readable")
    if not writable:
        findings.append("not_writable")
    return StoragePathCheck(
        path=str(path),
        kind=kind,
        exists=exists,
        is_file=is_file,
        parent_exists=parent_exists,
        readable=readable,
        writable=writable,
        available=not findings,
        findings=tuple(findings),
    )
