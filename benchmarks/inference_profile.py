"""Dependency-free inference and host-resource profiling.

The profiler accepts an injected callable, so it never starts a model server,
downloads weights, or requires network access. Host metrics are best-effort:
GPU telemetry is explicitly unavailable unless a caller supplies a sampler.
"""

from __future__ import annotations

import ctypes
import os
import time
import tracemalloc
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ResourceMetric(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    value: float | int | None = None
    unit: str
    available: bool
    source: str


class InferenceProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    iterations: int = Field(ge=1)
    elapsed_seconds: float = Field(ge=0.0)
    requests_per_second: float = Field(ge=0.0)
    python_peak_bytes: int = Field(ge=0)
    cpu_user_seconds: ResourceMetric
    cpu_system_seconds: ResourceMetric
    rss_peak_bytes: ResourceMetric
    gpu_memory_bytes: ResourceMetric
    outputs: tuple[Any, ...]


class AsyncInferenceProfiler:
    """Measure an injected async provider-boundary operation and host metrics."""

    def __init__(
        self,
        operation: Callable[[], Awaitable[Any]],
        *,
        gpu_memory_sampler: Callable[[], int | None] | None = None,
    ) -> None:
        self.operation = operation
        self.gpu_memory_sampler = gpu_memory_sampler

    async def run(self, *, iterations: int = 1, keep_outputs: bool = False) -> InferenceProfile:
        if iterations < 1:
            raise ValueError("iterations must be positive")
        before = _usage()
        gpu_before = self.gpu_memory_sampler() if self.gpu_memory_sampler else None
        outputs: list[Any] = []
        tracemalloc.start()
        started = time.perf_counter()
        try:
            for _ in range(iterations):
                result = await self.operation()
                if keep_outputs:
                    outputs.append(result)
        finally:
            elapsed = time.perf_counter() - started
            _, python_peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
        after = _usage()
        gpu_after = self.gpu_memory_sampler() if self.gpu_memory_sampler else None
        gpu_value = gpu_after if gpu_after is not None else gpu_before
        return _build_profile(
            iterations=iterations,
            elapsed=elapsed,
            python_peak=python_peak,
            before=before,
            after=after,
            gpu_value=gpu_value,
            outputs=outputs,
        )


class InferenceProfiler:
    """Measure an injected bounded inference operation and report host metrics."""

    def __init__(
        self,
        operation: Callable[[], Any],
        *,
        gpu_memory_sampler: Callable[[], int | None] | None = None,
    ) -> None:
        self.operation = operation
        self.gpu_memory_sampler = gpu_memory_sampler

    def run(self, *, iterations: int = 1, keep_outputs: bool = False) -> InferenceProfile:
        if iterations < 1:
            raise ValueError("iterations must be positive")
        before = _usage()
        gpu_before = self.gpu_memory_sampler() if self.gpu_memory_sampler else None
        outputs: list[Any] = []
        tracemalloc.start()
        started = time.perf_counter()
        try:
            for _ in range(iterations):
                result = self.operation()
                if keep_outputs:
                    outputs.append(result)
        finally:
            elapsed = time.perf_counter() - started
            _, python_peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
        after = _usage()
        gpu_after = self.gpu_memory_sampler() if self.gpu_memory_sampler else None
        gpu_value = gpu_after if gpu_after is not None else gpu_before
        return _build_profile(
            iterations=iterations,
            elapsed=elapsed,
            python_peak=python_peak,
            before=before,
            after=after,
            gpu_value=gpu_value,
            outputs=outputs,
        )


def _build_profile(
    *,
    iterations: int,
    elapsed: float,
    python_peak: int,
    before: tuple[float, float, int | None],
    after: tuple[float, float, int | None],
    gpu_value: int | None,
    outputs: list[Any],
) -> InferenceProfile:
    return InferenceProfile(
        iterations=iterations,
        elapsed_seconds=elapsed,
        requests_per_second=iterations / elapsed if elapsed else float("inf"),
        python_peak_bytes=python_peak,
        cpu_user_seconds=_metric_delta(before, after, "user"),
        cpu_system_seconds=_metric_delta(before, after, "system"),
        rss_peak_bytes=_rss_metric(after),
        gpu_memory_bytes=ResourceMetric(
            value=gpu_value,
            unit="bytes",
            available=gpu_value is not None,
            source="injected_sampler" if gpu_value is not None else "unavailable",
        ),
        outputs=tuple(outputs),
    )


def _usage() -> tuple[float, float, int | None]:
    user = time.process_time()
    rss = _windows_rss_bytes() if os.name == "nt" else None
    return user, 0.0, rss


def _metric_delta(
    before: tuple[float, float, int | None],
    after: tuple[float, float, int | None],
    field: str,
) -> ResourceMetric:
    index = {"user": 0, "system": 1}[field]
    return ResourceMetric(
        value=max(0.0, after[index] - before[index]),
        unit="seconds",
        available=True,
        source="time.process_time",
    )


def _rss_metric(usage: tuple[float, float, int | None]) -> ResourceMetric:
    value = usage[2]
    return ResourceMetric(
        value=value,
        unit="bytes",
        available=value is not None,
        source="GetProcessMemoryInfo" if value is not None else "unavailable",
    )


def _windows_rss_bytes() -> int | None:
    if os.name != "nt":
        return None

    class MemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("page_fault_count", ctypes.c_ulong),
            ("peak_working_set", ctypes.c_size_t),
            ("working_set", ctypes.c_size_t),
        ]

    try:
        process = ctypes.windll.kernel32.GetCurrentProcess()
        counters = MemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb)
    except (AttributeError, OSError):
        return None
    return int(counters.working_set) if ok else None
