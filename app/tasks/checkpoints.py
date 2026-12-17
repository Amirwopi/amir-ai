"""Atomic task checkpoints and conservative interrupted-operation recovery."""

from __future__ import annotations

import os
import tempfile
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import EventStore


class ResumeDecision(StrEnum):
    RESUME_PENDING = "resume_pending"
    INSPECT_INTERRUPTED = "inspect_interrupted"
    RESTART_REPEATABLE = "restart_repeatable"
    REQUIRE_HUMAN_REVIEW = "require_human_review"


class CheckpointRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    task_id: str = Field(min_length=1)
    schema_version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_completed_step_id: str | None = None
    pending_step_ids: list[str] = Field(default_factory=list)
    active_step_id: str | None = None
    active_step_started_at: datetime | None = None
    active_step_repeatable: bool = False
    completed_outputs: dict[str, Any] = Field(default_factory=dict)
    recovery_notes: list[str] = Field(default_factory=list)
    source_event_id: str | None = None
    active_operation_id: str | None = None
    active_idempotency_key: str | None = None
    completed_operation_ids: dict[str, str] = Field(default_factory=dict)
    completed_idempotency_keys: dict[str, str] = Field(default_factory=dict)
    budget_usage: dict[str, Any] = Field(default_factory=dict)
    owner_id: str | None = None
    lease_expires_at: datetime | None = None

    def resume_decision(self) -> ResumeDecision:
        if self.active_step_id is None:
            return ResumeDecision.RESUME_PENDING
        if self.active_step_repeatable:
            return ResumeDecision.RESTART_REPEATABLE
        return ResumeDecision.INSPECT_INTERRUPTED


class CheckpointStore:
    """One atomic JSON checkpoint per task, with checkpoint events in the event store."""

    def __init__(self, directory: Path, events: EventStore) -> None:
        self.directory = directory
        self.events = events
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, checkpoint: CheckpointRecord) -> CheckpointRecord:
        path = self._path(checkpoint.task_id)
        _atomic_write(path, checkpoint.model_dump_json(indent=None))
        event = self.events.append_event(
            event_type="task.checkpoint_recorded",
            task_id=checkpoint.task_id,
            payload={
                "checkpoint_id": checkpoint.checkpoint_id,
                "active_step_id": checkpoint.active_step_id,
                "last_completed_step_id": checkpoint.last_completed_step_id,
                "resume_decision": checkpoint.resume_decision().value,
                "active_operation_id": checkpoint.active_operation_id,
                "active_idempotency_key": checkpoint.active_idempotency_key,
                "completed_operation_ids": checkpoint.completed_operation_ids,
                "completed_idempotency_keys": checkpoint.completed_idempotency_keys,
            },
        )
        persisted = checkpoint.model_copy(update={"source_event_id": event.event_id})
        _atomic_write(path, persisted.model_dump_json(indent=None))
        return persisted

    def load(self, task_id: str) -> CheckpointRecord:
        path = self._path(task_id)
        with path.open("r", encoding="utf-8") as stream:
            return CheckpointRecord.model_validate_json(stream.read())

    def exists(self, task_id: str) -> bool:
        return self._path(task_id).is_file()

    def delete(self, task_id: str) -> None:
        self._path(task_id).unlink(missing_ok=True)

    def _path(self, task_id: str) -> Path:
        safe = "".join(
            character for character in task_id if character.isalnum() or character in "-_"
        )
        if not safe:
            raise ValueError("task ID cannot produce a safe checkpoint filename")
        return self.directory / f"{safe}.json"


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
