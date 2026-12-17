"""Typed skill contracts and immutable lifecycle revisions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.memory import MemoryProvenance


class SkillStatus(StrEnum):
    DRAFT = "draft"
    TESTING = "testing"
    REVIEW_REQUIRED = "review_required"
    APPROVED = "approved"
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    REJECTED = "rejected"
    ROLLBACK = "rollback"


class SkillRevision(BaseModel):
    """One immutable, auditable skill revision."""

    model_config = ConfigDict(extra="forbid")

    revision_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    skill_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=100_000)
    capabilities: tuple[str, ...] = Field(min_length=1)
    permissions: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    implementation_ref: str = Field(min_length=1, max_length=1_000)
    test_refs: tuple[str, ...] = ()
    provenance: MemoryProvenance
    status: SkillStatus = SkillStatus.DRAFT
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    supersedes_version: int | None = Field(default=None, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SkillInspection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    skill_id: str
    current: SkillRevision | None = None
    history: tuple[SkillRevision, ...] = ()
