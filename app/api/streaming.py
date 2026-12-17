"""Bounded provider-neutral streaming helpers for the local API."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

from app.inference import ChatMessage

from .models import ApiStreamChunk


class StreamLimitError(RuntimeError):
    """The provider exceeded the caller's explicit stream bounds."""


class StreamCancelled(RuntimeError):
    """The caller cancelled a stream before completion."""


async def bounded_stream(
    provider: Any,
    messages: Sequence[ChatMessage],
    *,
    request_id: str,
    max_chunks: int,
    max_bytes: int,
    is_cancelled: Callable[[], bool] | None = None,
) -> AsyncIterator[ApiStreamChunk]:
    """Yield bounded chunks and a terminal marker; never executes tool calls."""
    total_bytes = 0
    sequence = 0
    cancelled = is_cancelled or (lambda: False)
    try:
        async for text in provider.stream_chat(messages):
            if cancelled():
                raise StreamCancelled("stream cancelled")
            if sequence >= max_chunks:
                raise StreamLimitError("stream chunk limit exceeded")
            encoded_size = len(text.encode("utf-8"))
            if total_bytes + encoded_size > max_bytes:
                raise StreamLimitError("stream byte limit exceeded")
            yield ApiStreamChunk(request_id=request_id, sequence=sequence, text=text)
            sequence += 1
            total_bytes += encoded_size
    except (StreamCancelled, StreamLimitError):
        raise
    yield ApiStreamChunk(request_id=request_id, sequence=sequence, done=True)
