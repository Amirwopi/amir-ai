"""Durable local UI session events and deterministic projections."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.memory import PrivacyClass
from app.persistence import JsonlRecordStore

from .models import ChatMessageView


class SessionEventType(StrEnum):
    CREATED = "created"
    MESSAGE = "message"
    ARCHIVED = "archived"
    RENAMED = "renamed"
    REOPENED = "reopened"


class UiSessionEvent(BaseModel):
    """Immutable append-only event for one local UI session."""

    model_config = ConfigDict(extra="forbid")

    record_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str = Field(min_length=1, max_length=256)
    event_type: SessionEventType
    title: str | None = Field(default=None, max_length=500)
    role: Literal["user", "assistant", "system"] | None = None
    content: str = Field(default="", max_length=100_000)
    task_id: str | None = Field(default=None, max_length=256)
    privacy: PrivacyClass = PrivacyClass.PRIVATE
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class UiSession(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    archived: bool = False
    messages: tuple[ChatMessageView, ...] = ()
    task_ids: tuple[str, ...] = ()


class UiSessionStore:
    """Append-only session store with restart-safe projections."""

    def __init__(self, path: Path) -> None:
        self._records = JsonlRecordStore(path, UiSessionEvent)

    @property
    def path(self) -> Path:
        return self._records.path

    def events(self) -> list[UiSessionEvent]:
        return self._records.list_records()

    def create(self, title: str = "New session", *, session_id: str | None = None) -> UiSession:
        session_id = session_id or str(uuid.uuid4())
        if session_id in self._project_events():
            raise ValueError(f"session already exists: {session_id}")
        self._records.append(
            UiSessionEvent(
                session_id=session_id,
                event_type=SessionEventType.CREATED,
                title=title,
            )
        )
        return self.get(session_id)

    def append_message(
        self,
        session_id: str,
        role: Literal["user", "assistant", "system"],
        content: str,
        *,
        task_id: str | None = None,
        privacy: PrivacyClass = PrivacyClass.PRIVATE,
    ) -> UiSession:
        current = self.get(session_id, include_sensitive=True)
        if current.archived:
            raise ValueError("cannot append to an archived session")
        self._records.append(
            UiSessionEvent(
                session_id=session_id,
                event_type=SessionEventType.MESSAGE,
                role=role,
                content=content,
                task_id=task_id,
                privacy=privacy,
            )
        )
        return self.get(session_id)

    def archive(self, session_id: str) -> UiSession:
        self.get(session_id, include_sensitive=True)
        self._records.append(
            UiSessionEvent(
                session_id=session_id,
                event_type=SessionEventType.ARCHIVED,
            )
        )
        return self.get(session_id)

    def rename(self, session_id: str, title: str) -> UiSession:
        """Append a durable rename event; the newest rename wins in projections."""

        normalized = title.strip()
        if not normalized:
            raise ValueError("session title must not be empty")
        self.get(session_id, include_sensitive=True)
        self._records.append(
            UiSessionEvent(
                session_id=session_id,
                event_type=SessionEventType.RENAMED,
                title=normalized,
            )
        )
        return self.get(session_id)

    def reopen(self, session_id: str) -> UiSession:
        """Reopen an archived session by appending a durable reopen event."""

        current = self.get(session_id, include_sensitive=True)
        if not current.archived:
            raise ValueError("session is not archived")
        self._records.append(
            UiSessionEvent(
                session_id=session_id,
                event_type=SessionEventType.REOPENED,
            )
        )
        return self.get(session_id)

    def get(self, session_id: str, *, include_sensitive: bool = False) -> UiSession:
        events = self._project_events()
        history = events.get(session_id)
        if not history or history[0].event_type is not SessionEventType.CREATED:
            raise KeyError(f"unknown session ID: {session_id}")
        created = history[0]
        # The newest archive/reopen event decides the current open state, and
        # the newest rename event decides the displayed title.
        archived = False
        title = created.title or "New session"
        for item in history:
            if item.event_type is SessionEventType.ARCHIVED:
                archived = True
            elif item.event_type is SessionEventType.REOPENED:
                archived = False
            elif item.event_type is SessionEventType.RENAMED and item.title:
                title = item.title
        messages = tuple(
            ChatMessageView(
                role=item.role,  # type: ignore[arg-type]
                content=item.content,
                created_at=item.occurred_at,
            )
            for item in history
            if item.event_type is SessionEventType.MESSAGE
            and item.role is not None
            and (include_sensitive or item.privacy is not PrivacyClass.SENSITIVE)
        )
        task_ids = tuple(
            dict.fromkeys(
                item.task_id
                for item in history
                if item.event_type is SessionEventType.MESSAGE and item.task_id is not None
            )
        )
        return UiSession(
            session_id=session_id,
            title=title,
            created_at=created.occurred_at,
            updated_at=history[-1].occurred_at,
            archived=archived,
            messages=messages,
            task_ids=task_ids,
        )

    def list(self, *, include_sensitive: bool = False) -> list[UiSession]:
        session_ids = list(self._project_events())
        return [
            self.get(session_id, include_sensitive=include_sensitive) for session_id in session_ids
        ]

    def _project_events(self) -> dict[str, list[UiSessionEvent]]:
        projected: dict[str, list[UiSessionEvent]] = {}
        for event in self.events():
            projected.setdefault(event.session_id, []).append(event)
        return projected
