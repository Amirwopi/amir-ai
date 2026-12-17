"""Bounded performance measurements and resource-budget checks.

Usage::

    uv run python benchmarks/resource_budgets.py

The suite reports local measurements only. Budgets are deliberately broad smoke
budgets for regression detection, not universal hardware performance claims.
"""

from __future__ import annotations

import argparse
import tempfile
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.hardening import IsolatedProcessRunner, ProcessStatus
from app.memory import MemoryKind, MemoryProvenance, MemoryQuery, MemoryStore
from app.persistence import EventStore


class BenchmarkBudget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_elapsed_seconds: float = Field(gt=0.0)
    max_peak_bytes: int = Field(gt=0)


class BenchmarkMeasurement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    iterations: int = Field(ge=1)
    elapsed_seconds: float = Field(ge=0.0)
    peak_bytes: int = Field(ge=0)
    operations_per_second: float = Field(ge=0.0)


class BenchmarkCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    measurement: BenchmarkMeasurement
    budget: BenchmarkBudget
    passed: bool
    violations: tuple[str, ...] = ()


class BenchmarkReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checks: tuple[BenchmarkCheck, ...]
    passed: bool


def measure(
    name: str,
    operation: Callable[[], Any],
    *,
    iterations: int,
    budget: BenchmarkBudget,
) -> BenchmarkCheck:
    """Measure a bounded operation and compare it with an explicit budget."""
    if iterations < 1:
        raise ValueError("iterations must be positive")
    tracemalloc.start()
    started = time.perf_counter()
    try:
        for _ in range(iterations):
            operation()
        elapsed = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    measurement = BenchmarkMeasurement(
        name=name,
        iterations=iterations,
        elapsed_seconds=elapsed,
        peak_bytes=peak,
        operations_per_second=iterations / elapsed if elapsed else float("inf"),
    )
    violations: list[str] = []
    if elapsed > budget.max_elapsed_seconds:
        violations.append("elapsed_seconds_exceeded")
    if peak > budget.max_peak_bytes:
        violations.append("peak_bytes_exceeded")
    return BenchmarkCheck(
        measurement=measurement,
        budget=budget,
        passed=not violations,
        violations=tuple(violations),
    )


def run_suite(*, records: int = 64) -> BenchmarkReport:
    """Run bounded local benchmarks for canonical persistence and execution paths."""
    if records < 1 or records > 2_000:
        raise ValueError("records must be between 1 and 2000")
    checks: list[BenchmarkCheck] = []
    budget = BenchmarkBudget(max_elapsed_seconds=10.0, max_peak_bytes=128 * 1024 * 1024)
    with tempfile.TemporaryDirectory(prefix="amir-ai-benchmark-") as directory:
        root = Path(directory)
        events = EventStore(root / "events.jsonl")
        checks.append(
            measure(
                "persistence_append",
                lambda: events.append_event(event_type="benchmark.append"),
                iterations=records,
                budget=budget,
            )
        )
        checks.append(
            measure(
                "persistence_replay",
                lambda: list(events.iter_records()),
                iterations=1,
                budget=budget,
            )
        )
        memory = MemoryStore(root / "memory.jsonl")
        provenance = MemoryProvenance(source_type="benchmark")
        for index in range(records):
            memory.upsert(
                f"benchmark memory {index}",
                kind=MemoryKind.WORKING,
                provenance=provenance,
            )
        checks.append(
            measure(
                "memory_query",
                lambda: memory.query(MemoryQuery(exact_content="benchmark memory 0")),
                iterations=records,
                budget=budget,
            )
        )
        checks.append(
            measure(
                "isolated_process_execution",
                lambda: _run_isolated_success(),
                iterations=1,
                budget=budget,
            )
        )
    return BenchmarkReport(checks=tuple(checks), passed=all(check.passed for check in checks))


def _run_isolated_success() -> None:
    outcome = IsolatedProcessRunner().run(_benchmark_child, timeout_seconds=5.0)
    if outcome.status is not ProcessStatus.SUCCEEDED:
        raise RuntimeError(f"benchmark child did not succeed: {outcome.status}")


def _benchmark_child() -> str:
    return "ok"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", type=int, default=64)
    args = parser.parse_args()
    if args.records < 1 or args.records > 2_000:
        parser.error("--records must be between 1 and 2000")
    report = run_suite(records=args.records)
    for check in report.checks:
        measurement = check.measurement
        print(
            f"{measurement.name} iterations={measurement.iterations} "
            f"elapsed_seconds={measurement.elapsed_seconds:.6f} "
            f"peak_bytes={measurement.peak_bytes} passed={check.passed}"
        )
    raise SystemExit(0 if report.passed else 1)


if __name__ == "__main__":
    main()
