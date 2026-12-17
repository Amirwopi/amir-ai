import json

import httpx
import pytest

from app.config import Settings
from app.inference import (
    ChatMessage,
    ContextLimitError,
    LlamaCppProvider,
    ProviderConnectionError,
    ToolCallError,
)


class MockTransport(httpx.AsyncBaseTransport):
    def __init__(self, handler):
        self.handler = handler
        self.requests = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return await self.handler(request)


def make_provider(transport, **overrides):
    settings = Settings(base_url="http://test/v1", max_retries=0, **overrides)
    client = httpx.AsyncClient(transport=transport, base_url=settings.base_url)
    return LlamaCppProvider(settings, client=client), client


@pytest.mark.anyio
async def test_chat_normalizes_response_and_sends_settings():
    async def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "test-model", "meta": {}}]})
        payload = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert payload["model"] == "test-model"
        assert payload["messages"][0]["content"] == "hello"
        assert "reasoning_effort" not in payload
        return httpx.Response(
            200,
            json={
                "model": "test-model",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "hi"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"total_tokens": 3},
            },
        )

    transport = MockTransport(handler)
    provider, client = make_provider(transport, model="test-model")
    try:
        result = await provider.chat([ChatMessage(role="user", content="hello")])
    finally:
        await client.aclose()

    assert result.content == "hi"
    assert result.finish_reason == "stop"
    assert result.usage["total_tokens"] == 3


@pytest.mark.anyio
async def test_single_advertised_model_is_selected_when_unconfigured():
    async def handler(request):
        if request.url.path == "/v1/models":
            if request.method == "GET":
                return httpx.Response(200, json={"data": [{"id": "only-model", "meta": {}}]})
        if request.url.path == "/v1/chat/completions":
            payload = json.loads(request.content)
            assert payload["model"] == "only-model"
            return httpx.Response(
                200,
                json={"model": "only-model", "choices": [{"message": {"content": "ok"}}]},
            )
        return httpx.Response(404)

    transport = MockTransport(handler)
    provider, client = make_provider(transport, model=None)
    try:
        result = await provider.chat([ChatMessage(role="user", content="hello")])
    finally:
        await client.aclose()
    assert result.content == "ok"


@pytest.mark.anyio
async def test_health_returns_false_while_server_is_loading():
    async def handler(request):
        return httpx.Response(503, json={"error": {"message": "Loading model"}})

    transport = MockTransport(handler)
    provider, client = make_provider(transport)
    try:
        assert await provider.health() is False
    finally:
        await client.aclose()


@pytest.mark.anyio
async def test_health_and_models_use_documented_routes():
    async def handler(request):
        if request.url.path == "/v1/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "model-a"}, {"id": "model-b"}]})
        return httpx.Response(404)

    transport = MockTransport(handler)
    provider, client = make_provider(transport)
    try:
        assert await provider.health() is True
        assert await provider.available_models() == ["model-a", "model-b"]
    finally:
        await client.aclose()


@pytest.mark.anyio
async def test_stream_chat_yields_sse_content():
    async def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "stream-model", "meta": {}}]})
        body = b'data: {"choices":[{"delta":{"content":"he"}}]}\n\n'
        body += b'data: {"choices":[{"delta":{"content":"llo"}}]}\n\n'
        body += b"data: [DONE]\n\n"
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    transport = MockTransport(handler)
    provider, client = make_provider(transport)
    try:
        chunks = [
            chunk async for chunk in provider.stream_chat([ChatMessage(role="user", content="x")])
        ]
    finally:
        await client.aclose()

    assert chunks == ["he", "llo"]


@pytest.mark.anyio
async def test_context_limit_is_explicit():
    async def handler(request):
        return httpx.Response(400, content=b'{"error":"prompt too long for context"}')

    transport = MockTransport(handler)
    provider, client = make_provider(transport)
    try:
        with pytest.raises(ContextLimitError):
            await provider.chat([ChatMessage(role="user", content="x")])
    finally:
        await client.aclose()


@pytest.mark.anyio
async def test_connection_failure_is_wrapped():
    async def handler(request):
        raise httpx.ConnectError("offline", request=request)

    transport = MockTransport(handler)
    provider, client = make_provider(transport)
    try:
        with pytest.raises(ProviderConnectionError):
            await provider.health()
    finally:
        await client.aclose()


def test_tool_call_arguments_are_validated():
    payload = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "function": {"name": "read_file", "arguments": '{"path":"x"}'},
                        }
                    ],
                }
            }
        ]
    }
    result = LlamaCppProvider._parse_result(payload)
    assert result.tool_calls[0].arguments == {"path": "x"}

    payload["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "not-json"
    with pytest.raises(ToolCallError):
        LlamaCppProvider._parse_result(payload)
