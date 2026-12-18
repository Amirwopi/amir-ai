"""Event-sourced task repository with optimistic concurrency checks."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from app.observability import get_logger
from app.persistence import EventStore
from app.persistence.jsonl import EventRecord

from .models import ALLOWED_TRANSITIONS, Task, TaskError, TaskStatus


class InvalidTransitionError(ValueError):
    """The requested task status transition is not allowed."""


class ConcurrentTaskUpdateError(RuntimeError):
    """The caller attempted to mutate a stale task projection."""


class TaskHistoryCorruptionError(RuntimeError):
    """Persisted task events cannot form a valid lifecycle history."""


class TaskRepository:
    """Canonical task event writer and deterministic task projection reader."""

    def __init__(self, events: EventStore) -> None:
        self.events = events
        self._lock = threading.RLock()
        self.logger = get_logger("tasks")

    def create(
        self,
        objective: str,
        *,
        success_criteria: Iterable[str] = (),
        task_id: str | None = None,
        session_id: str | None = None,
    ) -> Task:
        task = Task(
            task_id=task_id or str(uuid.uuid4()),
            user_objective=objective,
            success_criteria=list(success_criteria),
        )
        event = self.events.append_event(
            event_type="task.created",
            task_id=task.task_id,
            session_id=session_id,
            payload={
                "objective": task.user_objective,
                "success_criteria": task.success_criteria,
                "created_at": task.created_at.isoformat(),
                "status": task.status.value,
            },
        )
        return task.model_copy(
            update={"related_event_ids": [event.event_id], "session_id": session_id, "version": 1}
        )

    def get(self, task_id: str) -> Task:
        events = list(self.events.for_task(task_id))
        if not events:
            raise KeyError(task_id)
        return self._project(events)

    def list(self, *, limit: int = 100) -> list[Task]:
        """Project every durable task, newest-created first, bounded by ``limit``.

        One full pass over the event store groups each task's events; each
        group is projected with the same deterministic rules as :meth:`get`.
        """

        if limit < 1:
            raise ValueError("limit must be positive")
        grouped: dict[str, list[EventRecord]] = {}
        for event in self.events.iter_records():
            if event.task_id is None:
                continue
            grouped.setdefault(event.task_id, []).append(event)
        tasks: list[Task] = []
        for task_id in reversed(list(grouped)):
            events = grouped[task_id]
            if events[0].event_type != "task.created":
                continue
            tasks.append(self._project(events))
            if len(tasks) >= limit:
                break
        return tasks

    def transition(
        self,
        task_id: str,
        target: TaskStatus,
        *,
        expected_version: int | None = None,
        reason: str | None = None,
        error: TaskError | None = None,
        correlation_id: str | None = None,
    ) -> Task:
        with self._lock, self.events.exclusive():
            current = self.get(task_id)
            if expected_version is not None and current.version != expected_version:
                raise ConcurrentTaskUpdateError(
                    f"task {task_id} is version {current.version}, expected {expected_version}"
                )
            if target not in ALLOWED_TRANSITIONS[current.status]:
                raise InvalidTransitionError(
                    f"invalid task transition: {current.status.value} -> {target.value}"
                )
            payload: dict[str, Any] = {"from": current.status.value, "to": target.value}
            if reason:
                payload["reason"] = reason
            if error:
                payload["error"] = error.model_dump(mode="json")
            event = self.events.append_unlocked(
                EventRecord(
                    event_type="task.status_changed",
                    task_id=task_id,
                    correlation_id=correlation_id,
                    causation_id=current.related_event_ids[-1]
                    if current.related_event_ids
                    else None,
                    payload=payload,
                )
            )
            return current.copy_for_transition(target, event_id=event.event_id).model_copy(
                update={"error": error if error else current.error}
            )

    def update_plan(
        self,
        task_id: str,
        plan: dict[str, Any],
        *,
        expected_version: int | None = None,
    ) -> Task:
        with self._lock, self.events.exclusive():
            current = self.get(task_id)
            if expected_version is not None and current.version != expected_version:
                raise ConcurrentTaskUpdateError("stale task version")
            event = self.events.append_unlocked(
                EventRecord(
                    event_type="task.plan_updated",
                    task_id=task_id,
                    causation_id=current.related_event_ids[-1]
                    if current.related_event_ids
                    else None,
                    payload={"plan": plan},
                )
            )
            return current.model_copy(
                update={
                    "plan": plan,
                    "updated_at": datetime.now(UTC),
                    "related_event_ids": [*current.related_event_ids, event.event_id],
                    "version": current.version + 1,
                }
            )

    @staticmethod
    def _project(events: list[EventRecord]) -> Task:
        first = events[0]
        if first.event_type != "task.created":
            raise ValueError("task event stream does not begin with task.created")
        payload = first.payload
        task = Task(
            task_id=first.task_id or "",
            user_objective=str(payload["objective"]),
            success_criteria=[str(item) for item in payload.get("success_criteria", [])],
            created_at=_parse_datetime(payload.get("created_at"), first.occurred_at),
            updated_at=first.occurred_at,
            session_id=first.session_id,
            related_event_ids=[first.event_id],
            version=1,
        )
        for event in events[1:]:
            task = task.model_copy(
                update={
                    "updated_at": event.occurred_at,
                    "related_event_ids": [*task.related_event_ids, event.event_id],
                    "version": task.version + 1,
                }
            )
            if event.event_type == "task.status_changed":
                source = TaskStatus(event.payload["from"])
                target = TaskStatus(event.payload["to"])
                if source is not task.status or target not in ALLOWED_TRANSITIONS[task.status]:
                    raise TaskHistoryCorruptionError(
                        f"invalid persisted transition for {task.task_id}: "
                        f"{task.status.value} -> {target.value}"
                    )
                task = task.model_copy(update={"status": target})
                if event.payload.get("error"):
                    task = task.model_copy(
                        update={"error": TaskError.model_validate(event.payload["error"])}
                    )
            elif event.event_type == "task.plan_updated":
                task = task.model_copy(update={"plan": event.payload["plan"]})
            elif event.event_type == "task.checkpoint_recorded":
                task = task.model_copy(
                    update={
                        "checkpoint_ids": [
                            *task.checkpoint_ids,
                            str(event.payload["checkpoint_id"]),
                        ]
                    }
                )
        return task


def _parse_datetime(value: Any, fallback: datetime) -> datetime:
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return fallback
