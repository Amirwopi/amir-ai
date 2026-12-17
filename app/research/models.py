"""Provider-neutral research contracts with explicit trust boundaries."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class SourceTrust(StrEnum):
    UNKNOWN = "unknown"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ContentTrust(StrEnum):
    UNTRUSTED = "untrusted"
    REVIEWED = "reviewed"


class ResearchStatus(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"


class ResearchObjective(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    question: str = Field(min_length=1, max_length=20_000)
    scope: tuple[str, ...] = ()
    max_sources: int = Field(default=20, ge=1, le=1_000)
    max_content_bytes: int = Field(default=1_000_000, ge=1_024, le=50_000_000)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ResearchSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    objective_id: str = Field(min_length=1)
    uri: HttpUrl | str
    title: str = Field(default="", max_length=10_000)
    adapter: str = Field(min_length=1, max_length=128)
    trust: SourceTrust = SourceTrust.UNKNOWN
    content_trust: ContentTrust = ContentTrust.UNTRUSTED
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    published_at: datetime | None = None
    content_hash: str | None = None
    content_bytes: int = Field(default=0, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ResearchEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    objective_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    quote: str = Field(min_length=1, max_length=100_000)
    locator: str = Field(default="", max_length=1_000)
    content_trust: ContentTrust = ContentTrust.UNTRUSTED
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)


class ResearchCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    objective_id: str = Field(min_length=1)
    evidence_id: str = Field(min_length=1)
    label: str = Field(min_length=1, max_length=256)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ResearchRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    objective_id: str = Field(min_length=1)
    status: ResearchStatus = ResearchStatus.DRAFT
    source_ids: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    citation_ids: tuple[str, ...] = ()
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None
