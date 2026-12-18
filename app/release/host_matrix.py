"""Multi-host release validation runner with honest unavailable reporting.

Release validation previously covered only the current host. This module runs
the same deterministic checks across a declared set of hosts and records one
typed outcome per host: passed, failed, or explicitly unavailable. A host
whose check raises a connection/transport error is reported as unavailable —
never passed by assumption. No host is invented, and results are deterministic
for identical inputs.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HostCheckStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


class HostCheckResult(BaseModel):
    """One host's outcome for one release validation check."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    result_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    host_id: str = Field(min_length=1, max_length=256)
    check_name: str = Field(min_length=1, max_length=256)
    status: HostCheckStatus
    detail: str = Field(default="", max_length=10_000)
    observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class HostMatrixReport(BaseModel):
    """Aggregated multi-host validation outcome."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    check_name: str
    host_count: int = Field(ge=0)
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    unavailable: int = Field(ge=0)
    results: tuple[HostCheckResult, ...]

    @property
    def complete(self) -> bool:
        return self.unavailable == 0 and self.failed == 0


class HostCheckRunner:
    """Run one named check across declared hosts with typed unavailable states."""

    def __init__(
        self,
        hosts: dict[str, Callable[[], Any]],
        *,
        unavailable_errors: tuple[type[BaseException], ...] = (
            ConnectionError,
            TimeoutError,
            OSError,
        ),
    ) -> None:
        if not hosts:
            raise ValueError("at least one host is required")
        self.hosts = dict(hosts)
        self.unavailable_errors = unavailable_errors

    def run(self, check_name: str, check: Callable[[Any], None]) -> HostMatrixReport:
        if not check_name.strip():
            raise ValueError("check_name is required")
        results: list[HostCheckResult] = []
        for host_id in sorted(self.hosts):
            adapter = self.hosts[host_id]
            try:
                outcome = adapter()
                check(outcome)
            except self.unavailable_errors as exc:
                results.append(
                    HostCheckResult(
                        host_id=host_id,
                        check_name=check_name,
                        status=HostCheckStatus.UNAVAILABLE,
                        detail=f"{type(exc).__name__}: {exc}",
                    )
                )
            except Exception as exc:
                results.append(
                    HostCheckResult(
                        host_id=host_id,
                        check_name=check_name,
                        status=HostCheckStatus.FAILED,
                        detail=f"{type(exc).__name__}: {exc}",
                    )
                )
            else:
                results.append(
                    HostCheckResult(
                        host_id=host_id,
                        check_name=check_name,
                        status=HostCheckStatus.PASSED,
                    )
                )
        passed = sum(1 for item in results if item.status is HostCheckStatus.PASSED)
        failed = sum(1 for item in results if item.status is HostCheckStatus.FAILED)
        unavailable = sum(1 for item in results if item.status is HostCheckStatus.UNAVAILABLE)
        return HostMatrixReport(
            check_name=check_name,
            host_count=len(results),
            passed=passed,
            failed=failed,
            unavailable=unavailable,
            results=tuple(results),
        )
