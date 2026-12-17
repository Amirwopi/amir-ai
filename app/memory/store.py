"""Append-only canonical memory storage and deterministic retrieval."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.persistence import JsonlRecordStore

from .models import (
    MemoryAction,
    MemoryEvent,
    MemoryExport,
    MemoryHit,
    MemoryInspection,
    MemoryKind,
    MemoryProvenance,
    MemoryQuery,
    PrivacyClass,
)


class MemoryStore:
    """Rebuildable memory projection over an append-only JSONL event stream."""

    def __init__(self, path: Path) -> None:
        self._records = JsonlRecordStore(path, MemoryEvent)

    @property
    def path(self) -> Path:
        return self._records.path

    def append(self, event: MemoryEvent) -> MemoryEvent:
        return self._records.append(event)

    def events(self) -> list[MemoryEvent]:
        return self._records.list_records()

    def inspect(self, memory_id: str) -> MemoryInspection:
        history = tuple(event for event in self.events() if event.memory_id == memory_id)
        if not history:
            raise KeyError(f"unknown memory ID: {memory_id}")
        current = self.current(include_expired=True).get(memory_id)
        return MemoryInspection(
            memory_id=memory_id,
            current=current,
            history=history,
            deleted=current is None,
        )

    def upsert(
        self,
        content: str,
        *,
        kind: MemoryKind,
        provenance: MemoryProvenance,
        memory_id: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        confidence: float = 1.0,
        privacy: PrivacyClass = PrivacyClass.PRIVATE,
        user_id: str | None = None,
        session_id: str | None = None,
        expires_at: datetime | None = None,
        causation_id: str | None = None,
        created_at: datetime | None = None,
    ) -> MemoryEvent:
        return self.append(
            MemoryEvent(
                memory_id=memory_id or _new_memory_id(),
                action=MemoryAction.UPSERT,
                kind=kind,
                content=content,
                metadata=dict(metadata or {}),
                provenance=provenance,
                confidence=confidence,
                privacy=privacy,
                user_id=user_id,
                session_id=session_id,
                expires_at=expires_at,
                causation_id=causation_id,
                created_at=created_at or datetime.now(UTC),
            )
        )

    def correct(
        self,
        memory_id: str,
        *,
        provenance: MemoryProvenance,
        content: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        confidence: float | None = None,
        privacy: PrivacyClass | None = None,
        expires_at: datetime | None = None,
    ) -> MemoryEvent:
        current = self.current(include_expired=True).get(memory_id)
        if current is None:
            raise KeyError(f"unknown memory ID: {memory_id}")
        return self.upsert(
            content if content is not None else current.content,
            kind=current.kind,
            provenance=provenance,
            memory_id=memory_id,
            metadata=current.metadata if metadata is None else metadata,
            confidence=current.confidence if confidence is None else confidence,
            privacy=current.privacy if privacy is None else privacy,
            user_id=current.user_id,
            session_id=current.session_id,
            expires_at=expires_at if expires_at is not None else current.expires_at,
            causation_id=current.record_id,
        )

    def delete(
        self,
        memory_id: str,
        *,
        provenance: MemoryProvenance,
        causation_id: str | None = None,
    ) -> MemoryEvent:
        current = self.current(include_expired=True).get(memory_id)
        if current is None:
            raise KeyError(f"unknown memory ID: {memory_id}")
        return self.append(
            MemoryEvent(
                memory_id=memory_id,
                action=MemoryAction.DELETE,
                kind=current.kind,
                provenance=provenance,
                privacy=current.privacy,
                user_id=current.user_id,
                session_id=current.session_id,
                causation_id=causation_id,
            )
        )

    def current(self, *, include_expired: bool = True) -> dict[str, MemoryEvent]:
        projection: dict[str, MemoryEvent] = {}
        for event in self.events():
            if event.action is MemoryAction.DELETE:
                projection.pop(event.memory_id, None)
            else:
                projection[event.memory_id] = event
        if include_expired:
            return projection
        now = datetime.now(UTC)
        return {
            memory_id: event
            for memory_id, event in projection.items()
            if not _is_expired(event, now)
        }

    def query(self, query: MemoryQuery | None = None) -> list[MemoryHit]:
        request = query or MemoryQuery()
        now = datetime.now(UTC)
        hits: list[MemoryHit] = []
        for event in self.current(include_expired=True).values():
            if not request.include_expired and _is_expired(event, now):
                continue
            if event.privacy is PrivacyClass.SENSITIVE and not request.include_sensitive:
                continue
            if request.exact_content is not None and event.content != request.exact_content:
                continue
            if request.kind is not None and event.kind is not request.kind:
                continue
            if request.user_id is not None and event.user_id != request.user_id:
                continue
            if request.session_id is not None and event.session_id != request.session_id:
                continue
            if request.created_after is not None and event.created_at <= request.created_after:
                continue
            if request.created_before is not None and event.created_at >= request.created_before:
                continue
            if not _metadata_matches(event.metadata, request.metadata):
                continue
            score, attribution = _score(event, request)
            hits.append(MemoryHit(memory=event, score=score, attribution=attribution))
        hits.sort(key=lambda hit: (hit.score, hit.memory.created_at), reverse=True)
        return hits[: request.limit]

    def export(self, query: MemoryQuery | None = None) -> MemoryExport:
        request = query or MemoryQuery()
        visible_query = request.model_copy(update={"include_sensitive": False})
        records = [hit.memory for hit in self.query(visible_query)]
        sensitive_count = sum(
            1
            for event in self.current(include_expired=visible_query.include_expired).values()
            if event.privacy is PrivacyClass.SENSITIVE
            and _matches_without_privacy(event, visible_query)
        )
        return MemoryExport(records=records, redacted_sensitive=sensitive_count)

    def purge_expired(self, *, provenance: MemoryProvenance) -> int:
        now = datetime.now(UTC)
        expired = [
            event
            for event in self.current(include_expired=True).values()
            if _is_expired(event, now)
        ]
        for event in expired:
            self.delete(event.memory_id, provenance=provenance)
        return len(expired)


class WorkingMemory:
    """Restart-safe bounded working-memory view with deterministic compaction."""

    def __init__(
        self,
        store: MemoryStore,
        *,
        max_items: int = 32,
        provenance: MemoryProvenance | None = None,
        session_id: str | None = None,
    ) -> None:
        if max_items < 1:
            raise ValueError("max_items must be positive")
        self.store = store
        self.max_items = max_items
        self.provenance = provenance or MemoryProvenance(source_type="working_memory")
        self.session_id = session_id

    def add(
        self,
        content: str,
        *,
        metadata: Mapping[str, Any] | None = None,
        confidence: float = 1.0,
        privacy: PrivacyClass = PrivacyClass.PRIVATE,
    ) -> MemoryEvent:
        event = self.store.upsert(
            content,
            kind=MemoryKind.WORKING,
            provenance=self.provenance,
            metadata=metadata,
            confidence=confidence,
            privacy=privacy,
            session_id=self.session_id,
        )
        self.compact()
        return event

    def snapshot(self) -> list[MemoryEvent]:
        current = self.store.current(include_expired=False)
        order = {
            event.memory_id: index
            for index, event in enumerate(self.store.events())
            if event.memory_id in current
        }
        entries = [
            event
            for event in current.values()
            if event.kind is MemoryKind.WORKING and event.session_id == self.session_id
        ]
        return sorted(
            entries,
            key=lambda event: (event.created_at, order[event.memory_id]),
            reverse=True,
        )

    def compact(self) -> int:
        current = self.store.current(include_expired=False)
        order = {
            event.memory_id: index
            for index, event in enumerate(self.store.events())
            if event.memory_id in current
        }
        entries = sorted(
            current.values(),
            key=lambda event: (event.created_at, order[event.memory_id]),
            reverse=True,
        )
        entries = [
            event
            for event in entries
            if event.kind is MemoryKind.WORKING and event.session_id == self.session_id
        ]
        removed = 0
        for event in entries[self.max_items :]:
            self.store.delete(
                event.memory_id,
                provenance=MemoryProvenance(
                    source_type="working_memory",
                    method="compaction",
                    details={"max_items": self.max_items},
                ),
            )
            removed += 1
        return removed


def _new_memory_id() -> str:
    import uuid

    return str(uuid.uuid4())


def _is_expired(event: MemoryEvent, now: datetime) -> bool:
    return event.expires_at is not None and event.expires_at <= now


def _metadata_matches(metadata: Mapping[str, Any], requested: Mapping[str, Any]) -> bool:
    return all(metadata.get(key) == value for key, value in requested.items())


def _matches_without_privacy(event: MemoryEvent, query: MemoryQuery) -> bool:
    if not query.include_expired and _is_expired(event, datetime.now(UTC)):
        return False
    if query.exact_content is not None and event.content != query.exact_content:
        return False
    if query.kind is not None and event.kind is not query.kind:
        return False
    if query.user_id is not None and event.user_id != query.user_id:
        return False
    if query.session_id is not None and event.session_id != query.session_id:
        return False
    return _metadata_matches(event.metadata, query.metadata)


def _score(event: MemoryEvent, query: MemoryQuery) -> tuple[float, tuple[str, ...]]:
    score = event.confidence
    attribution: list[str] = ["confidence"]
    if query.exact_content is not None:
        score += 100.0
        attribution.append("exact_content")
    if query.metadata:
        score += 10.0
        attribution.append("metadata")
    if query.kind is not None:
        score += 5.0
        attribution.append("kind")
    if query.user_id is not None or query.session_id is not None:
        score += 2.0
        attribution.append("scope")
    return score, tuple(attribution)
