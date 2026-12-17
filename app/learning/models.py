"""Canonical learning evidence and metric contracts."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class OutcomeLabel(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    INCONCLUSIVE = "inconclusive"


class LearningEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    task_id: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    outcome: OutcomeLabel
    duration_seconds: float = Field(ge=0.0)
    steps_planned: int = Field(ge=0)
    steps_completed: int = Field(ge=0)
    tool_calls: int = Field(ge=0)
    verification_calls: int = Field(ge=0)
    recovery_count: int = Field(ge=0)
    failure_codes: tuple[str, ...] = ()
    source_event_ids: tuple[str, ...] = ()
    feedback_score: float | None = Field(default=None, ge=0.0, le=1.0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)


class LearningFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feedback_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    evidence_id: str = Field(min_length=1)
    score: float = Field(ge=0.0, le=1.0)
    note: str = Field(default="", max_length=10_000)
    source: str = Field(min_length=1, max_length=128)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class LearningMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sample_count: int = Field(ge=0)
    success_count: int = Field(ge=0)
    failure_count: int = Field(ge=0)
    inconclusive_count: int = Field(ge=0)
    success_rate: float = Field(ge=0.0, le=1.0)
    failure_rate: float = Field(ge=0.0, le=1.0)
    average_duration_seconds: float = Field(ge=0.0)
    average_steps_completed: float = Field(ge=0.0)
    average_feedback_score: float | None = Field(default=None, ge=0.0, le=1.0)


class RegressionReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    regressed: bool
    reasons: tuple[str, ...] = ()
    baseline: LearningMetrics
    candidate: LearningMetrics
    success_rate_delta: float
    failure_rate_delta: float
    duration_delta_ratio: float
