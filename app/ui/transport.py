"""Typed local UI transport adapter over durable session state."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.memory import PrivacyClass

from .sessions import UiSession, UiSessionStore


class UiRoute(StrEnum):
    SESSION_CREATE = "sessions.create"
    SESSION_LIST = "sessions.list"
    SESSION_GET = "sessions.get"
    SESSION_MESSAGE = "sessions.message"
    SESSION_ARCHIVE = "sessions.archive"
    SESSION_RENAME = "sessions.rename"
    SESSION_REOPEN = "sessions.reopen"


class UiRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: UiRoute
    session_id: str | None = None
    title: str | None = Field(default=None, max_length=500)
    role: Literal["user", "assistant", "system"] | None = None
    content: str | None = Field(default=None, max_length=100_000)
    task_id: str | None = Field(default=None, max_length=256)
    privacy: PrivacyClass = PrivacyClass.PRIVATE
    include_sensitive: bool = False
    bearer_token: str | None = None


class UiResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    route: UiRoute
    body: UiSession | tuple[UiSession, ...]


class UiStreamEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int = Field(ge=0)
    text: str
    done: bool = False


class UiTransport:
    """Framework-independent request adapter; it has no browser/runtime dependency."""

    def __init__(self, sessions: UiSessionStore) -> None:
        self.sessions = sessions

    def handle(self, request: UiRequest) -> UiResponse:
        if request.route is UiRoute.SESSION_CREATE:
            return UiResponse(
                route=request.route,
                body=self.sessions.create(
                    request.title or "New session", session_id=request.session_id
                ),
            )
        if request.route is UiRoute.SESSION_LIST:
            return UiResponse(
                route=request.route,
                body=tuple(self.sessions.list(include_sensitive=request.include_sensitive)),
            )
        if request.session_id is None:
            raise ValueError("session_id is required")
        if request.route is UiRoute.SESSION_GET:
            return UiResponse(
                route=request.route,
                body=self.sessions.get(
                    request.session_id,
                    include_sensitive=request.include_sensitive,
                ),
            )
        if request.route is UiRoute.SESSION_MESSAGE:
            if request.role is None or request.content is None:
                raise ValueError("role and content are required")
            return UiResponse(
                route=request.route,
                body=self.sessions.append_message(
                    request.session_id,
                    request.role,
                    request.content,
                    task_id=request.task_id,
                    privacy=request.privacy,
                ),
            )
        if request.route is UiRoute.SESSION_ARCHIVE:
            return UiResponse(route=request.route, body=self.sessions.archive(request.session_id))
        if request.route is UiRoute.SESSION_RENAME:
            if not request.title:
                raise ValueError("title is required")
            return UiResponse(
                route=request.route,
                body=self.sessions.rename(request.session_id, request.title),
            )
        if request.route is UiRoute.SESSION_REOPEN:
            return UiResponse(route=request.route, body=self.sessions.reopen(request.session_id))
        raise ValueError(f"unsupported UI route: {request.route}")


def project_stream_events(
    chunks: Iterable[str], *, max_chunks: int = 256, max_bytes: int = 1_000_000
) -> Iterator[UiStreamEvent]:
    """Project already-produced text chunks into bounded UI events."""
    if max_chunks < 1 or max_bytes < 1:
        raise ValueError("stream bounds must be positive")
    total_bytes = 0
    for sequence, text in enumerate(chunks):
        if sequence >= max_chunks:
            raise ValueError("UI stream chunk limit exceeded")
        encoded_size = len(text.encode("utf-8"))
        if total_bytes + encoded_size > max_bytes:
            raise ValueError("UI stream byte limit exceeded")
        yield UiStreamEvent(sequence=sequence, text=text)
        total_bytes += encoded_size
    yield UiStreamEvent(sequence=sequence + 1 if "sequence" in locals() else 0, text="", done=True)
