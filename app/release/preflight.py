"""Dependency-free, report-only release preflight checks."""

from __future__ import annotations

import re
import subprocess
import tomllib
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class FindingSeverity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class ReleaseFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    severity: FindingSeverity
    message: str
    path: str | None = None


class ReleaseReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    findings: tuple[ReleaseFinding, ...]


_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|password|passwd|secret|private[_-]?key|token)\b\s*[:=]\s*['\"]([A-Za-z0-9_./+=-]{16,})['\"]"
)
_PACKAGE_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")


class ReleasePreflight:
    """Validate release invariants without modifying the repository."""

    REQUIRED_FILES = (
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "LICENSE",
        "TODO.md",
        "TESTING.md",
        "CHANGELOG.md",
        "amir-ai-threat-model.md",
    )

    def __init__(
        self,
        root: Path,
        *,
        command: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        self.root = root
        self.command = command or subprocess.run

    def run(self, *, require_clean: bool = True, remote: str | None = None) -> ReleaseReport:
        findings: list[ReleaseFinding] = []
        self._required_files(findings)
        self._lock_consistency(findings)
        self._offline_metadata(findings)
        self._tracked_secrets(findings)
        if require_clean:
            self._git_clean(findings)
        if remote is not None:
            self._remote_sync(findings, remote)
        return ReleaseReport(
            passed=not any(item.severity is FindingSeverity.ERROR for item in findings),
            findings=tuple(findings),
        )

    def _required_files(self, findings: list[ReleaseFinding]) -> None:
        for relative in self.REQUIRED_FILES:
            if not (self.root / relative).is_file():
                findings.append(
                    ReleaseFinding(
                        code="missing_artifact",
                        severity=FindingSeverity.ERROR,
                        message="required release artifact is missing",
                        path=relative,
                    )
                )

    def _lock_consistency(self, findings: list[ReleaseFinding]) -> None:
        pyproject = self.root / "pyproject.toml"
        lock = self.root / "uv.lock"
        if not pyproject.is_file() or not lock.is_file():
            return
        try:
            project = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            locked = tomllib.loads(lock.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            findings.append(
                ReleaseFinding(
                    code="invalid_metadata",
                    severity=FindingSeverity.ERROR,
                    message=f"release metadata cannot be parsed: {type(exc).__name__}",
                )
            )
            return
        project_data = project.get("project", {})
        locked_package = next(
            (
                item
                for item in locked.get("package", [])
                if item.get("name") == project_data.get("name")
            ),
            None,
        )
        if locked_package is None or locked_package.get("version") != project_data.get("version"):
            findings.append(
                ReleaseFinding(
                    code="lock_mismatch",
                    severity=FindingSeverity.ERROR,
                    message="uv.lock does not contain the current project name/version",
                    path="uv.lock",
                )
            )
        lock_python = "".join(str(locked.get("requires-python", "")).split())
        project_python = "".join(str(project_data.get("requires-python", "")).split())
        if lock_python != project_python:
            findings.append(
                ReleaseFinding(
                    code="python_constraint_mismatch",
                    severity=FindingSeverity.ERROR,
                    message="pyproject and uv.lock Python constraints differ",
                    path="uv.lock",
                )
            )

    def _offline_metadata(self, findings: list[ReleaseFinding]) -> None:
        pyproject = self.root / "pyproject.toml"
        lock = self.root / "uv.lock"
        if not pyproject.is_file() or not lock.is_file():
            return
        try:
            project = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            locked = tomllib.loads(lock.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            return
        project_data = project.get("project", {})
        dependency_declarations = list(project_data.get("dependencies", []))
        dependency_declarations.extend(project_data.get("optional-dependencies", {}).get("dev", []))
        declared = {
            match.group(1).lower()
            for dependency in dependency_declarations
            if (match := _PACKAGE_NAME.match(str(dependency)))
        }
        locked_names = {
            item.get("name", "").lower() for item in locked.get("package", []) if item.get("name")
        }
        missing = sorted(declared - locked_names)
        if missing:
            findings.append(
                ReleaseFinding(
                    code="offline_dependency_missing",
                    severity=FindingSeverity.ERROR,
                    message="uv.lock is missing declared packages: " + ", ".join(missing),
                    path="uv.lock",
                )
            )
        unsupported_sources = [
            item.get("name", "unknown")
            for item in locked.get("package", [])
            if item.get("name") != project_data.get("name")
            and item.get("source", {}).get("registry") not in {"https://pypi.org/simple"}
        ]
        if unsupported_sources:
            findings.append(
                ReleaseFinding(
                    code="offline_source_unsupported",
                    severity=FindingSeverity.WARNING,
                    message="lock contains non-standard package sources: "
                    + ", ".join(sorted(unsupported_sources)),
                    path="uv.lock",
                )
            )

    def _tracked_secrets(self, findings: list[ReleaseFinding]) -> None:
        result = self._run_git("ls-files", "-z")
        if result.returncode != 0:
            findings.append(
                ReleaseFinding(
                    code="git_unavailable",
                    severity=FindingSeverity.WARNING,
                    message="tracked-file secret scan could not run",
                )
            )
            return
        for raw_path in result.stdout.split("\x00"):
            if not raw_path or Path(raw_path).suffix.lower() not in {
                ".py",
                ".md",
                ".toml",
                ".json",
                ".yml",
                ".yaml",
                ".txt",
            }:
                continue
            path = self.root / raw_path
            try:
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if raw_path.startswith("tests\\") or raw_path.startswith("tests/"):
                continue
            if _SECRET_ASSIGNMENT.search(content):
                findings.append(
                    ReleaseFinding(
                        code="secret_like_content",
                        severity=FindingSeverity.ERROR,
                        message="tracked file contains secret-like assignment syntax",
                        path=raw_path,
                    )
                )

    def _git_clean(self, findings: list[ReleaseFinding]) -> None:
        result = self._run_git("status", "--porcelain")
        if result.returncode == 0 and result.stdout.strip():
            findings.append(
                ReleaseFinding(
                    code="dirty_tree",
                    severity=FindingSeverity.ERROR,
                    message="working tree contains uncommitted changes",
                )
            )

    def _remote_sync(self, findings: list[ReleaseFinding], remote: str) -> None:
        local = self._run_git("rev-parse", "HEAD")
        upstream = self._run_git("ls-remote", remote, "refs/heads/main")
        if local.returncode != 0 or upstream.returncode != 0:
            findings.append(
                ReleaseFinding(
                    code="remote_unavailable",
                    severity=FindingSeverity.ERROR,
                    message="local or remote commit could not be resolved",
                )
            )
            return
        remote_head = upstream.stdout.split()[0] if upstream.stdout.split() else ""
        if local.stdout.strip() != remote_head:
            findings.append(
                ReleaseFinding(
                    code="remote_mismatch",
                    severity=FindingSeverity.ERROR,
                    message="local HEAD differs from remote main",
                )
            )

    def _run_git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.command(
            ["git", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
