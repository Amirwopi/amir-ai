"""Report-only cross-platform filesystem permission and ACL inspection."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Sequence
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class PermissionStatus(StrEnum):
    PASS = "pass"
    DENIED = "denied"
    UNAVAILABLE = "unavailable"


class AclSource(StrEnum):
    WINDOWS_ICACLS = "icacls"
    POSIX_GETFACL = "getfacl"
    NONE = "none"


class FilesystemPermissionCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    exists: bool
    within_root: bool
    readable: bool
    writable: bool
    status: PermissionStatus
    acl_status: PermissionStatus
    acl_source: AclSource
    findings: tuple[str, ...] = ()


class FilesystemPermissionReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    root: str
    passed: bool
    complete: bool
    checks: tuple[FilesystemPermissionCheck, ...] = ()


Command = Callable[..., subprocess.CompletedProcess[str]]


def inspect_filesystem_permissions(
    root: Path,
    paths: Sequence[Path | str] = (),
    *,
    command: Command | None = None,
) -> FilesystemPermissionReport:
    """Inspect filesystem access without changing ACLs, modes, or file contents.

    ``paths`` may contain absolute paths or paths relative to ``root``. ACL
    discovery is best-effort and read-only: Windows uses ``icacls path`` and
    POSIX uses ``getfacl --absolute-names path`` when available. Missing ACL
    utilities are represented as ``UNAVAILABLE`` and do not fabricate results.
    """
    try:
        resolved_root = root.expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return FilesystemPermissionReport(
            root=str(root),
            passed=False,
            complete=False,
            checks=(
                FilesystemPermissionCheck(
                    path=str(root),
                    exists=False,
                    within_root=False,
                    readable=False,
                    writable=False,
                    status=PermissionStatus.DENIED,
                    acl_status=PermissionStatus.UNAVAILABLE,
                    acl_source=AclSource.NONE,
                    findings=("root_unavailable",),
                ),
            ),
        )

    candidates = [resolved_root, *(_candidate_path(resolved_root, item) for item in paths)]
    checks = tuple(_inspect_path(resolved_root, candidate, command) for candidate in candidates)
    return FilesystemPermissionReport(
        root=str(resolved_root),
        passed=all(check.status is not PermissionStatus.DENIED for check in checks),
        complete=all(check.acl_status is not PermissionStatus.UNAVAILABLE for check in checks),
        checks=checks,
    )


def _candidate_path(root: Path, value: Path | str) -> Path:
    candidate = Path(value)
    return (
        (root / candidate).resolve(strict=False)
        if not candidate.is_absolute()
        else candidate.resolve(strict=False)
    )


def _inspect_path(root: Path, path: Path, command: Command | None) -> FilesystemPermissionCheck:
    within_root = _is_within(path, root)
    exists = path.exists()
    readable = exists and os.access(path, os.R_OK)
    writable = exists and os.access(path, os.W_OK)
    findings: list[str] = []
    if not within_root:
        findings.append("outside_root")
    if not exists:
        findings.append("not_found")
    if exists and not readable:
        findings.append("not_readable")
    if exists and not writable:
        findings.append("not_writable")

    acl_status, acl_source, acl_findings = _inspect_acl(path, command)
    findings.extend(acl_findings)
    status = PermissionStatus.PASS
    if not within_root or (exists and not readable):
        status = PermissionStatus.DENIED
    elif not exists:
        status = PermissionStatus.UNAVAILABLE
    return FilesystemPermissionCheck(
        path=str(path),
        exists=exists,
        within_root=within_root,
        readable=readable,
        writable=writable,
        status=status,
        acl_status=acl_status,
        acl_source=acl_source,
        findings=tuple(findings),
    )


def _inspect_acl(
    path: Path,
    command: Command | None,
) -> tuple[PermissionStatus, AclSource, tuple[str, ...]]:
    if not path.exists():
        return PermissionStatus.UNAVAILABLE, AclSource.NONE, ("acl_target_missing",)
    if os.name == "nt":
        executable = shutil.which("icacls")
        source = AclSource.WINDOWS_ICACLS
        args = [executable or "icacls", str(path)]
    else:
        executable = shutil.which("getfacl")
        source = AclSource.POSIX_GETFACL
        args = [executable or "getfacl", "--absolute-names", str(path)]
    if executable is None and command is None:
        return PermissionStatus.UNAVAILABLE, AclSource.NONE, ("acl_utility_unavailable",)
    runner = command or subprocess.run
    result = runner(args, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return PermissionStatus.UNAVAILABLE, source, ("acl_read_failed",)
    return PermissionStatus.PASS, source, ()


def _is_within(path: Path, root: Path) -> bool:
    try:
        normalized_path = os.path.normcase(os.path.abspath(str(path)))
        normalized_root = os.path.normcase(os.path.abspath(str(root)))
        return os.path.commonpath([normalized_path, normalized_root]) == normalized_root
    except ValueError:
        return False
