"""Deterministic application and local inference diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.inference import LlamaCppProvider
from app.inference.errors import InferenceError

from .logging import get_logger, log_event


class DiagnosticStatus(StrEnum):
    READY = "ready"
    LOADING = "loading"
    UNAVAILABLE = "unavailable"
    INFERENCE_FAILED = "inference_failed"
    CONFIGURATION_ERROR = "configuration_error"


class DiagnosticResult(BaseModel):
    component: str
    status: DiagnosticStatus
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    details: dict[str, Any] = Field(default_factory=dict)


class RuntimeDiagnostics:
    """Reports runtime state without launching or modifying llama-server."""

    def __init__(self, provider: LlamaCppProvider) -> None:
        self.provider = provider
        self.logger = get_logger("diagnostics")

    async def inference(self) -> DiagnosticResult:
        try:
            if not await self.provider.health():
                result = DiagnosticResult(
                    component="llama-server",
                    status=DiagnosticStatus.LOADING,
                    details={"message": "server is unavailable or still loading"},
                )
                log_event(self.logger, 30, "inference_not_ready", result.details["message"])
                return result
            models = await self.provider.available_models()
            result = DiagnosticResult(
                component="llama-server",
                status=DiagnosticStatus.READY,
                details={"models": models},
            )
            log_event(
                self.logger, 20, "inference_ready", "local inference is ready", data=result.details
            )
            return result
        except InferenceError as exc:
            result = DiagnosticResult(
                component="llama-server",
                status=DiagnosticStatus.INFERENCE_FAILED,
                details={"error_type": type(exc).__name__, "message": str(exc)},
            )
            log_event(self.logger, 40, "inference_diagnostic_failed", str(exc))
            return result
