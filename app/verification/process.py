"""Opt-in process runner contract and an explicitly allowlisted implementation."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Iterable
from typing import Protocol, runtime_checkable

from .errors import ProcessNotAllowedError
from .models import ProcessRequest, ProcessResult


@runtime_checkable
class ProcessRunner(Protocol):
    """Injected execution boundary; verification never spawns processes on its own."""

    def run(self, request: ProcessRequest) -> ProcessResult: ...


class AllowlistedSubprocessRunner:
    """Subprocess runner that only executes explicitly allowlisted executables.

    This runner is never installed by default. Callers must construct it with an
    explicit executable allowlist and inject it into ``VerificationEngine``.
    ``shell=False`` is always used and output is captured as UTF-8.
    """

    def __init__(
        self,
        allowed_commands: Iterable[str],
        *,
        default_timeout_seconds: float = 10.0,
    ) -> None:
        allowed = tuple(dict.fromkeys(command for command in allowed_commands if command))
        if not allowed:
            raise ValueError("allowed_commands must contain at least one executable")
        if default_timeout_seconds <= 0:
            raise ValueError("default_timeout_seconds must be positive")
        self._allowed = frozenset(allowed)
        self.default_timeout_seconds = default_timeout_seconds

    @property
    def allowed_commands(self) -> frozenset[str]:
        return self._allowed

    def run(self, request: ProcessRequest) -> ProcessResult:
        if request.command[0] not in self._allowed:
            raise ProcessNotAllowedError(f"executable is not allowlisted: {request.command[0]}")
        timeout = min(request.timeout_seconds, self.default_timeout_seconds)
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                request.command,
                cwd=request.cwd,
                timeout=timeout,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return ProcessResult(
                exit_code=-1,
                stdout=_coerce_output(exc.stdout),
                stderr=_coerce_output(exc.stderr),
                timed_out=True,
                duration_ms=max(0.0, (time.perf_counter() - started) * 1000),
            )
        return ProcessResult(
            exit_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            timed_out=False,
            duration_ms=max(0.0, (time.perf_counter() - started) * 1000),
        )


def _coerce_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
