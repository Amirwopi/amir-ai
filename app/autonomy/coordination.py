"""Durable multi-task coordination and isolation policy."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import JsonlRecordStore

from .queue import DurableAutonomyQueue, QueueJob, QueueJobStatus


class CoordinationStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"


class CoordinationGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    group_id: str = Field(min_length=1, max_length=256)
    status: CoordinationStatus = CoordinationStatus.ACTIVE
    max_concurrent: int = Field(default=1, ge=1, le=100)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CoordinationStore:
    """Append-only group policy store with latest-revision projection."""

    def __init__(self, path: Path) -> None:
        self._records = JsonlRecordStore(path, CoordinationGroup)

    @property
    def path(self) -> Path:
        return self._records.path

    def events(self) -> list[CoordinationGroup]:
        return self._records.list_records()

    def current(self) -> dict[str, CoordinationGroup]:
        groups: dict[str, CoordinationGroup] = {}
        for group in self.events():
            groups[group.group_id] = group
        return groups

    def create(self, group_id: str, *, max_concurrent: int = 1) -> CoordinationGroup:
        if group_id in self.current():
            raise ValueError(f"coordination group already exists: {group_id}")
        group = CoordinationGroup(group_id=group_id, max_concurrent=max_concurrent)
        return self._records.append(group)

    def set_paused(self, group_id: str, paused: bool) -> CoordinationGroup:
        current = self.current().get(group_id)
        if current is None:
            raise KeyError(group_id)
        return self._records.append(
            current.model_copy(
                update={
                    "record_id": str(uuid.uuid4()),
                    "status": CoordinationStatus.PAUSED if paused else CoordinationStatus.ACTIVE,
                    "updated_at": datetime.now(UTC),
                }
            )
        )

    def get(self, group_id: str) -> CoordinationGroup:
        group = self.current().get(group_id)
        if group is None:
            raise KeyError(group_id)
        return group


class MultiTaskCoordinator:
    """Apply group isolation and concurrency policy without executing jobs."""

    def __init__(self, queue: DurableAutonomyQueue, groups: CoordinationStore) -> None:
        self.queue = queue
        self.groups = groups

    def enqueue(
        self, task_id: str, group_id: str, payload: dict[str, Any] | None = None, **kwargs: Any
    ) -> QueueJob:
        self.groups.get(group_id)
        return self.queue.enqueue(
            task_id,
            payload,
            coordination_group_id=group_id,
            **kwargs,
        )

    def filter_due(self, jobs: list[QueueJob], *, group_id: str | None = None) -> list[QueueJob]:
        current = self.queue.current()
        running = {
            key: sum(
                1
                for item in current.values()
                if item.coordination_group_id == key and item.status is QueueJobStatus.RUNNING
            )
            for key in self.groups.current()
        }
        selected: list[QueueJob] = []
        for job in jobs:
            if group_id is not None and job.coordination_group_id != group_id:
                continue
            if job.coordination_group_id is None:
                if group_id is None:
                    selected.append(job)
                continue
            group = self.groups.current().get(job.coordination_group_id)
            if group is None or group.status is CoordinationStatus.PAUSED:
                continue
            if running[job.coordination_group_id] >= group.max_concurrent:
                continue
            selected.append(job)
            running[job.coordination_group_id] += 1
        return selected
