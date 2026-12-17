import json

import httpx
import pytest

from app.config import Settings
from app.inference import ChatMessage, LlamaCppProvider
from benchmarks.inference_profile import AsyncInferenceProfiler


class MockTransport(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "profile-model"}]})
        payload = json.loads(request.content)
        assert payload["model"] == "profile-model"
        return httpx.Response(
            200,
            json={
                "model": "profile-model",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "profiled"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )


@pytest.mark.anyio
async def test_async_profiler_measures_real_provider_boundary_without_server():
    settings = Settings(base_url="http://profile/v1", model="profile-model", max_retries=0)
    client = httpx.AsyncClient(transport=MockTransport(), base_url=settings.base_url)
    provider = LlamaCppProvider(settings, client=client)
    try:
        profile = await AsyncInferenceProfiler(
            lambda: provider.chat([ChatMessage(role="user", content="hello")])
        ).run(iterations=3, keep_outputs=True)
    finally:
        await client.aclose()

    assert profile.iterations == 3
    assert profile.requests_per_second > 0
    assert profile.elapsed_seconds >= 0
    assert profile.python_peak_bytes > 0
    assert profile.cpu_user_seconds.available
    assert profile.cpu_system_seconds.available
    assert profile.rss_peak_bytes.available or profile.rss_peak_bytes.source == "unavailable"
    assert not profile.gpu_memory_bytes.available
    assert [result.content for result in profile.outputs] == ["profiled"] * 3


@pytest.mark.anyio
async def test_async_profiler_rejects_non_positive_iterations():
    with pytest.raises(ValueError, match="positive"):
        await AsyncInferenceProfiler(lambda: _empty()).run(iterations=0)


async def _empty():
    return None
