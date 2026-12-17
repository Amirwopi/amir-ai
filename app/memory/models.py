"""Canonical, provider-independent memory contracts."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MemoryKind(StrEnum):
    WORKING = "working"
    EPISODIC = "episodic"
    FACT = "fact"
    PROCEDURAL = "procedural"


class PrivacyClass(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"
    SENSITIVE = "sensitive"


class MemoryAction(StrEnum):
    UPSERT = "upsert"
    DELETE = "delete"


class MemoryProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_type: str = Field(min_length=1, max_length=128)
    source_id: str | None = Field(default=None, max_length=256)
    method: str = Field(default="application", min_length=1, max_length=128)
    verified: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class MemoryEvent(BaseModel):
    """One immutable canonical memory event."""

    model_config = ConfigDict(extra="forbid")

    record_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    memory_id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1)
    action: MemoryAction
    kind: MemoryKind
    content: str = Field(default="", max_length=1_000_000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    provenance: MemoryProvenance
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    privacy: PrivacyClass = PrivacyClass.PRIVATE
    user_id: str | None = Field(default=None, max_length=256)
    session_id: str | None = Field(default=None, max_length=256)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    causation_id: str | None = None


class MemoryHit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    memory: MemoryEvent
    score: float = Field(ge=0.0)
    attribution: tuple[str, ...] = ()


class MemoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exact_content: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    kind: MemoryKind | None = None
    user_id: str | None = None
    session_id: str | None = None
    created_after: datetime | None = None
    created_before: datetime | None = None
    include_expired: bool = False
    include_sensitive: bool = False
    limit: int = Field(default=50, ge=1, le=1_000)


class MemoryExport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exported_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    records: list[MemoryEvent] = Field(default_factory=list)
    redacted_sensitive: int = 0


class MemoryInspection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    memory_id: str
    current: MemoryEvent | None = None
    history: tuple[MemoryEvent, ...] = ()
    deleted: bool = False
