"""Dependency-free process-isolated callable execution boundary."""

from __future__ import annotations

import multiprocessing as mp
import queue
import time
import uuid
from collections.abc import Callable
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProcessStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CRASHED = "crashed"
    CANCELLED = "cancelled"


class ProcessOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    operation_id: str = Field(min_length=1)
    status: ProcessStatus
    result: Any = None
    error_type: str | None = None
    elapsed_ms: int = Field(ge=0)


class IsolatedProcessRunner:
    """Run one picklable callable in a child process with fail-closed outcomes."""

    def __init__(self, *, start_method: str = "spawn") -> None:
        if start_method not in mp.get_all_start_methods():
            raise ValueError(f"unsupported multiprocessing start method: {start_method}")
        self.context = mp.get_context(start_method)

    def run(
        self,
        function: Callable[[], Any],
        *,
        timeout_seconds: float,
        cancel: Callable[[], bool] | None = None,
        operation_id: str | None = None,
    ) -> ProcessOutcome:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        operation_id = operation_id or str(uuid.uuid4())
        started = time.monotonic()
        output: Any = self.context.Queue(maxsize=1)
        process = self.context.Process(target=_worker, args=(function, output), daemon=True)
        try:
            process.start()
        except (AttributeError, OSError, TypeError) as exc:
            output.close()
            output.join_thread()
            return ProcessOutcome(
                operation_id=operation_id,
                status=ProcessStatus.FAILED,
                result=None,
                error_type=type(exc).__name__,
                elapsed_ms=max(0, int((time.monotonic() - started) * 1000)),
            )
        status = ProcessStatus.CRASHED
        result: Any = None
        error_type: str | None = None
        try:
            while process.is_alive():
                if cancel is not None and cancel():
                    status = ProcessStatus.CANCELLED
                    process.terminate()
                    break
                if time.monotonic() - started >= timeout_seconds:
                    status = ProcessStatus.TIMED_OUT
                    process.terminate()
                    break
                time.sleep(0.005)
            process.join(timeout=1.0)
            if status is ProcessStatus.CRASHED and process.exitcode == 0:
                try:
                    child_status, payload = output.get_nowait()
                except queue.Empty:
                    status = ProcessStatus.CRASHED
                    error_type = "MissingChildOutcome"
                else:
                    if child_status == ProcessStatus.SUCCEEDED.value:
                        status = ProcessStatus.SUCCEEDED
                        result = payload
                    else:
                        status = ProcessStatus.FAILED
                        error_type = str(payload)
        finally:
            if process.is_alive():
                process.kill()
                process.join(timeout=1.0)
            output.close()
            output.join_thread()
        return ProcessOutcome(
            operation_id=operation_id,
            status=status,
            result=result,
            error_type=error_type,
            elapsed_ms=max(0, int((time.monotonic() - started) * 1000)),
        )


def _worker(function: Callable[[], Any], output: Any) -> None:
    try:
        output.put((ProcessStatus.SUCCEEDED.value, function()))
    except Exception as exc:  # noqa: BLE001 - child boundary serializes failure class only
        output.put((ProcessStatus.FAILED.value, type(exc).__name__))
