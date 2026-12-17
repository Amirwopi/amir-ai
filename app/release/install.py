"""Report-only isolated offline installation smoke validation."""

from __future__ import annotations

import platform
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .matrix import validate_release_matrix


class InstallStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNAVAILABLE = "unavailable"


class InstallTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    platform: str = Field(min_length=1)
    python_executable: str | None = None

    @property
    def available(self) -> bool:
        return self.python_executable is not None


class InstallFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    command: tuple[str, ...] = ()


class InstallCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    target: str = Field(min_length=1)
    status: InstallStatus
    findings: tuple[InstallFinding, ...] = ()


class OfflineInstallReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    complete: bool
    checks: tuple[InstallCheck, ...] = ()


Command = Callable[..., subprocess.CompletedProcess[str]]


def current_install_targets() -> tuple[InstallTarget, ...]:
    """Return the current interpreter and explicit unavailable peer platforms."""
    current = sys.platform
    peers = tuple(
        InstallTarget(name=name, platform=name)
        for name in ("win32", "linux", "darwin")
        if name != current
    )
    return (
        InstallTarget(
            name=f"{current}-{platform.machine().lower()}",
            platform=current,
            python_executable=sys.executable,
        ),
        *peers,
    )


def validate_offline_install(
    root: Path,
    *,
    targets: Sequence[InstallTarget] | None = None,
    command: Command | None = None,
) -> OfflineInstallReport:
    """Build and smoke-install a wheel in temporary environments only.

    The installed package is checked with ``--offline --no-index --no-deps``;
    dependency resolution is intentionally a separate release concern because a
    target-specific wheelhouse may not exist on the current host. Missing peer
    interpreters are reported as ``UNAVAILABLE`` rather than treated as passes.
    """
    runner = command or subprocess.run
    checks: list[InstallCheck] = [_metadata_check(root)]
    selected = tuple(targets or current_install_targets())
    with tempfile.TemporaryDirectory(prefix="amir-ai-offline-") as temporary:
        workspace = Path(temporary)
        artifact_dir = workspace / "dist"
        artifact_dir.mkdir()
        build = _run(
            runner,
            ["uv", "build", "--wheel", "--out-dir", str(artifact_dir)],
            root,
        )
        artifact = next(iter(sorted(artifact_dir.glob("*.whl"))), None)
        checks.append(
            _command_check(
                "build_wheel",
                "host",
                build,
                passed=build.returncode == 0 and artifact is not None,
                missing_code="artifact_missing",
                missing_message="uv build produced no wheel artifact",
            )
        )
        if build.returncode != 0 or artifact is None:
            return _report(checks, selected)

        for target in selected:
            checks.extend(_install_target(runner, root, workspace, artifact, target))
    return _report(checks, selected)


def _metadata_check(root: Path) -> InstallCheck:
    report = validate_release_matrix(root)
    check = report.checks[0] if report.checks else None
    if check is None or check.passed:
        return InstallCheck(name="metadata", target="host", status=InstallStatus.PASS)
    return InstallCheck(
        name="metadata",
        target="host",
        status=InstallStatus.FAIL,
        findings=tuple(
            InstallFinding(code=item.code, message=item.message) for item in check.findings
        ),
    )


def _install_target(
    runner: Command,
    root: Path,
    workspace: Path,
    artifact: Path,
    target: InstallTarget,
) -> tuple[InstallCheck, ...]:
    if not target.available:
        return (
            InstallCheck(
                name="offline_install",
                target=target.name,
                status=InstallStatus.UNAVAILABLE,
                findings=(
                    InstallFinding(
                        code="platform_interpreter_unavailable",
                        message=f"no local Python interpreter is available for {target.platform}",
                    ),
                ),
            ),
        )

    environment = workspace / target.name
    create = _run(
        runner,
        ["uv", "venv", "--python", target.python_executable or "", str(environment)],
        root,
    )
    create_check = _command_check(
        "create_environment",
        target.name,
        create,
        passed=create.returncode == 0,
        missing_code="environment_creation_failed",
        missing_message="uv could not create the isolated environment",
    )
    if create_check.status is InstallStatus.FAIL:
        return (create_check,)

    python_path = _environment_python(environment)
    install_args = [
        "uv",
        "pip",
        "install",
        "--offline",
        "--no-index",
        "--no-deps",
        "--python",
        str(python_path),
        str(artifact),
    ]
    install = _run(runner, install_args, root)
    install_check = _command_check(
        "offline_install",
        target.name,
        install,
        passed=install.returncode == 0,
        missing_code="offline_install_failed",
        missing_message="offline wheel installation failed",
        command=install_args,
    )
    if install_check.status is InstallStatus.FAIL:
        return create_check, install_check

    smoke_args = [
        str(python_path),
        "-c",
        "import app; from importlib.metadata import version; assert version('amir-ai')",
    ]
    smoke = _run(runner, smoke_args, root)
    return (
        create_check,
        install_check,
        _command_check(
            "import_smoke",
            target.name,
            smoke,
            passed=smoke.returncode == 0,
            missing_code="import_smoke_failed",
            missing_message="installed package could not be imported",
            command=smoke_args,
        ),
    )


def _environment_python(environment: Path) -> Path:
    return environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def _run(runner: Command, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return runner(args, cwd=cwd, capture_output=True, text=True, check=False)


def _command_check(
    name: str,
    target: str,
    result: subprocess.CompletedProcess[str],
    *,
    passed: bool,
    missing_code: str,
    missing_message: str,
    command: list[str] | None = None,
) -> InstallCheck:
    findings = (
        ()
        if passed
        else (
            InstallFinding(
                code=missing_code,
                message=missing_message,
                command=tuple(command or result.args if isinstance(result.args, list) else ()),
            ),
        )
    )
    return InstallCheck(
        name=name,
        target=target,
        status=InstallStatus.PASS if passed else InstallStatus.FAIL,
        findings=findings,
    )


def _report(checks: list[InstallCheck], targets: Sequence[InstallTarget]) -> OfflineInstallReport:
    return OfflineInstallReport(
        passed=not any(check.status is InstallStatus.FAIL for check in checks),
        complete=all(target.available for target in targets),
        checks=tuple(checks),
    )
