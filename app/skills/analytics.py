"""Append-only skill usage and lifecycle analytics."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import JsonlRecordStore


class SkillUsageOutcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    INCONCLUSIVE = "inconclusive"


class SkillUsageEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    skill_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    outcome: SkillUsageOutcome
    duration_seconds: float = Field(ge=0.0)
    source_task_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SkillLifecycleEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    skill_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    status: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SkillUsageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    skill_id: str
    version: int
    invocation_count: int = Field(ge=0)
    success_count: int = Field(ge=0)
    failure_count: int = Field(ge=0)
    inconclusive_count: int = Field(ge=0)
    success_rate: float = Field(ge=0.0, le=1.0)
    average_duration_seconds: float = Field(ge=0.0)
    lifecycle_status: str | None = None


class SkillAnalytics:
    """Rebuildable reports over canonical usage and lifecycle JSONL streams."""

    def __init__(self, usage_path: Path, lifecycle_path: Path | None = None) -> None:
        self._usage = JsonlRecordStore(usage_path, SkillUsageEvent)
        self._lifecycle = JsonlRecordStore(
            lifecycle_path or usage_path.with_name(f"{usage_path.stem}.lifecycle.jsonl"),
            SkillLifecycleEvent,
        )

    def record_usage(self, event: SkillUsageEvent) -> SkillUsageEvent:
        return self._usage.append(event)

    def record_lifecycle(self, event: SkillLifecycleEvent) -> SkillLifecycleEvent:
        return self._lifecycle.append(event)

    def usage(self) -> list[SkillUsageEvent]:
        return self._usage.list_records()

    def lifecycle(self) -> list[SkillLifecycleEvent]:
        return self._lifecycle.list_records()

    def summaries(self) -> list[SkillUsageSummary]:
        lifecycle = {(event.skill_id, event.version): event.status for event in self.lifecycle()}
        grouped: dict[tuple[str, int], list[SkillUsageEvent]] = {}
        for event in self.usage():
            grouped.setdefault((event.skill_id, event.version), []).append(event)
        summaries: list[SkillUsageSummary] = []
        for (skill_id, version), events in sorted(grouped.items()):
            success_count = sum(event.outcome is SkillUsageOutcome.SUCCESS for event in events)
            failure_count = sum(event.outcome is SkillUsageOutcome.FAILURE for event in events)
            inconclusive_count = len(events) - success_count - failure_count
            summaries.append(
                SkillUsageSummary(
                    skill_id=skill_id,
                    version=version,
                    invocation_count=len(events),
                    success_count=success_count,
                    failure_count=failure_count,
                    inconclusive_count=inconclusive_count,
                    success_rate=success_count / len(events),
                    average_duration_seconds=sum(event.duration_seconds for event in events)
                    / len(events),
                    lifecycle_status=lifecycle.get((skill_id, version)),
                )
            )
        return summaries

    def summary_for(self, skill_id: str, version: int) -> SkillUsageSummary | None:
        return next(
            (
                summary
                for summary in self.summaries()
                if summary.skill_id == skill_id and summary.version == version
            ),
            None,
        )
