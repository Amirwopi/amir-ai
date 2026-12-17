"""Rebuildable episodic memories derived from canonical task histories."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from app.persistence import EventRecord, EventStore

from .models import MemoryEvent, MemoryKind, MemoryProvenance
from .store import MemoryStore

_EPISODE_NAMESPACE = uuid.UUID("9f4d0d5d-5d38-4ef8-9dd0-1f93a8f3f42c")


class EpisodicMemoryBuilder:
    """Project completed, verification-clean task histories into memory."""

    def __init__(self, events: EventStore, memory: MemoryStore) -> None:
        self.events = events
        self.memory = memory

    def derive_task(self, task_id: str) -> MemoryEvent | None:
        history = list(self.events.for_task(task_id))
        episode = _build_episode(history)
        if episode is None:
            return None
        memory_id, content, metadata, created_at = episode
        existing = self.memory.current(include_expired=True).get(memory_id)
        if (
            existing is not None
            and existing.content == content
            and existing.metadata == metadata
            and existing.created_at == created_at
        ):
            return existing
        return self.memory.upsert(
            content,
            kind=MemoryKind.EPISODIC,
            provenance=MemoryProvenance(
                source_type="task_history",
                source_id=task_id,
                method="verified_task_projection",
                verified=True,
                details={"event_count": len(history)},
            ),
            memory_id=memory_id,
            metadata=metadata,
            confidence=1.0,
            created_at=created_at,
            causation_id=history[-1].event_id,
        )

    def rebuild(self, task_ids: Iterable[str] | None = None) -> list[MemoryEvent]:
        ids = task_ids if task_ids is not None else _task_ids(self.events.list_records())
        derived: list[MemoryEvent] = []
        for task_id in ids:
            event = self.derive_task(task_id)
            if event is not None:
                derived.append(event)
        return derived


def _build_episode(
    history: list[EventRecord],
) -> tuple[str, str, dict[str, Any], datetime] | None:
    if not history or history[0].event_type != "task.created" or not history[0].task_id:
        return None
    status_events = [event for event in history if event.event_type == "task.status_changed"]
    if not status_events or status_events[-1].payload.get("to") != "completed":
        return None
    if any(event.event_type == "task.step_failed" for event in history):
        return None
    verification = [event for event in history if event.event_type == "task.verification_recorded"]
    if any(event.payload.get("status") != "PASS" for event in verification):
        return None
    task_id = history[0].task_id
    objective = str(history[0].payload.get("objective", ""))
    completed_steps = [
        str(event.payload.get("step_id"))
        for event in history
        if event.event_type == "task.step_completed" and event.payload.get("step_id")
    ]
    memory_id = str(uuid.uuid5(_EPISODE_NAMESPACE, task_id))
    metadata: dict[str, Any] = {
        "task_id": task_id,
        "objective": objective,
        "status": "completed",
        "completed_step_ids": completed_steps,
        "verification_count": len(verification),
        "source_event_ids": [event.event_id for event in history],
    }
    content = f"Completed task: {objective}"
    return memory_id, content, metadata, history[0].occurred_at.astimezone(UTC)


def _task_ids(events: Iterable[EventRecord]) -> list[str]:
    return list(dict.fromkeys(event.task_id for event in events if event.task_id))
