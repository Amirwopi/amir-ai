"""Optional live model-server profiling with explicit unavailability.

``benchmarks/inference_profile.py`` measures injected provider operations.
This harness extends coverage to a *live* ``llama-server``: given an explicit
base URL it probes the server, and either profiles a bounded number of real
chat completions through ``AsyncInferenceProfiler`` or returns an explicit
unavailable report with the transport reason. The harness never starts a
server, never downloads a model, and never fabricates hardware metrics.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from benchmarks.inference_profile import AsyncInferenceProfiler, InferenceProfile

_UNAVAILABLE_METRIC = {"value": None, "unit": "bytes", "available": False, "source": "unavailable"}


class LiveProfileReport(BaseModel):
    """Either a measured live profile or an explicit unavailability report."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    available: bool
    reason: str
    base_url: str
    profile: InferenceProfile | None = None
    probed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def _unavailable_profile(iterations: int) -> InferenceProfile:
    return InferenceProfile(
        iterations=max(iterations, 1),
        elapsed_seconds=0.0,
        requests_per_second=0.0,
        python_peak_bytes=0,
        cpu_user_seconds=_UNAVAILABLE_METRIC,
        cpu_system_seconds=_UNAVAILABLE_METRIC,
        rss_peak_bytes=_UNAVAILABLE_METRIC,
        gpu_memory_bytes=_UNAVAILABLE_METRIC,
        outputs=(),
    )


class LiveInferenceProfiler:
    """Profile a reachable llama-server, or report unavailability honestly."""

    def __init__(
        self,
        base_url: str,
        *,
        model: str,
        prompt: str = "Reply with the single word: ready",
        timeout_seconds: float = 5.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.prompt = prompt
        self.timeout_seconds = timeout_seconds

    def probe(self) -> None:
        """Raise a connection error when the model server is not reachable."""

        import httpx

        try:
            response = httpx.get(f"{self.base_url}/health", timeout=self.timeout_seconds)
            response.raise_for_status()
        except httpx.HTTPStatusError:
            return  # reachable but no /health endpoint; chat completions decide
        except httpx.HTTPError as exc:
            raise ConnectionError(f"model server unreachable: {type(exc).__name__}") from exc

    async def run(self, *, iterations: int = 3, keep_outputs: bool = False) -> LiveProfileReport:
        try:
            self.probe()
        except ConnectionError as exc:
            return LiveProfileReport(
                available=False,
                reason=str(exc),
                base_url=self.base_url,
                profile=_unavailable_profile(iterations),
            )

        operation = self._completion_operation()
        profiler = AsyncInferenceProfiler(operation)
        profile = await profiler.run(iterations=iterations, keep_outputs=keep_outputs)
        return LiveProfileReport(
            available=True,
            reason="measured against the live model server",
            base_url=self.base_url,
            profile=profile,
        )

    def _completion_operation(self) -> Any:
        from app.config import Settings, get_settings
        from app.inference import ChatMessage
        from app.inference.llama_cpp import LlamaCppProvider

        settings: Settings = get_settings()
        data = settings.model_copy(
            update={
                "base_url": self.base_url,
                "model": self.model,
                "timeout": max(self.timeout_seconds, 10.0),
            }
        )

        async def operation() -> Any:
            provider = LlamaCppProvider(data)
            try:
                return await provider.chat(
                    [ChatMessage(role="user", content=self.prompt)],
                    max_tokens=16,
                )
            finally:
                await provider.aclose()

        return operation


__all__ = ["LiveInferenceProfiler", "LiveProfileReport"]
