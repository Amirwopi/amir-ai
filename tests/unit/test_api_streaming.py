import json
from http.client import HTTPConnection
from pathlib import Path

import pytest

from app.api import ApiConfig, ApiLifecycle, LocalApiService
from app.api.streaming import StreamLimitError, bounded_stream
from app.inference import ChatMessage
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository


class FakeStreamProvider:
    def __init__(self, chunks: list[str]) -> None:
        self.chunks = chunks

    async def stream_chat(self, messages):
        assert messages
        for chunk in self.chunks:
            yield chunk


def make_service(tmp_path: Path, provider: FakeStreamProvider) -> LocalApiService:
    events = EventStore(tmp_path / "events.jsonl")
    return LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        config=ApiConfig(bearer_token="secret"),
        stream_provider=provider,
    )


@pytest.mark.anyio
async def test_bounded_stream_emits_terminal_chunk_and_enforces_bounds():
    provider = FakeStreamProvider(["سلام", " world"])
    request = [ChatMessage(role="user", content="hello")]
    chunks = [
        chunk
        async for chunk in bounded_stream(
            provider,
            request,
            request_id="request-1",
            max_chunks=2,
            max_bytes=100,
        )
    ]

    assert [chunk.text for chunk in chunks] == ["سلام", " world", ""]
    assert chunks[-1].done
    with pytest.raises(StreamLimitError, match="chunk limit"):
        _ = [
            chunk
            async for chunk in bounded_stream(
                provider,
                request,
                request_id="request-2",
                max_chunks=1,
                max_bytes=100,
            )
        ]


@pytest.mark.anyio
async def test_bounded_stream_observes_cancellation():
    provider = FakeStreamProvider(["first", "second"])
    cancelled = False

    def is_cancelled() -> bool:
        return cancelled

    stream = bounded_stream(
        provider,
        [ChatMessage(role="user", content="hello")],
        request_id="request-3",
        max_chunks=2,
        max_bytes=100,
        is_cancelled=is_cancelled,
    )
    first = await anext(stream)
    cancelled = True
    with pytest.raises(RuntimeError, match="cancelled"):
        await anext(stream)
    assert first.text == "first"


def test_http_stream_returns_ndjson_and_audit_events(tmp_path: Path):
    lifecycle = ApiLifecycle(make_service(tmp_path, FakeStreamProvider(["one", "two"])))
    address = lifecycle.start()
    try:
        connection = HTTPConnection(address[0], address[1], timeout=5)
        body = json.dumps(
            {
                "route": "chat.stream",
                "bearer_token": "secret",
                "payload": {
                    "messages": [{"role": "user", "content": "hello"}],
                    "max_chunks": 4,
                },
            }
        ).encode()
        connection.request(
            "POST", "/v1/stream", body=body, headers={"Content-Type": "application/json"}
        )
        response = connection.getresponse()
        lines = [json.loads(line) for line in response.read().splitlines()]
        connection.close()
    finally:
        lifecycle.stop()

    assert response.status == 200
    assert response.getheader("Content-Type") == "application/x-ndjson"
    assert [line["text"] for line in lines] == ["one", "two", ""]
    assert lines[-1]["done"] is True
    event_types = [event.event_type for event in lifecycle.service.events.list_records()]
    assert event_types == ["api.stream.started", "api.stream.completed"]
