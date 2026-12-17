"""Typed plugin manifests and immutable lifecycle revisions."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.memory import MemoryProvenance


class PluginStatus(StrEnum):
    DRAFT = "draft"
    TESTING = "testing"
    REVIEW_REQUIRED = "review_required"
    APPROVED = "approved"
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    REJECTED = "rejected"
    ROLLBACK = "rollback"


class PluginIsolation(StrEnum):
    PROCESS = "process"
    CONTAINER = "container"
    NONE = "none"


class PluginPermission(StrEnum):
    FILESYSTEM_READ = "filesystem.read"
    NETWORK_READ = "network.read"
    PROCESS_EXECUTE = "process.execute"
    TOOL_REGISTER = "tool.register"
    MEMORY_READ = "memory.read"
    MEMORY_WRITE = "memory.write"


class PluginRevision(BaseModel):
    """One immutable plugin manifest revision; it contains no executable object."""

    model_config = ConfigDict(extra="forbid")

    revision_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    plugin_id: str = Field(min_length=1, max_length=256)
    version: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=100_000)
    capabilities: tuple[str, ...] = Field(min_length=1)
    permissions: tuple[PluginPermission, ...] = ()
    dependencies: tuple[str, ...] = ()
    entrypoint: str = Field(min_length=1, max_length=1_000)
    manifest_version: int = Field(default=1, ge=1)
    isolation: PluginIsolation = PluginIsolation.PROCESS
    test_refs: tuple[str, ...] = ()
    provenance: MemoryProvenance
    status: PluginStatus = PluginStatus.DRAFT
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    supersedes_version: int | None = Field(default=None, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("capabilities", "dependencies", "test_refs")
    @classmethod
    def no_blank_values(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not value.strip() for value in values):
            raise ValueError("plugin manifest values must not be blank")
        return values

    @field_validator("entrypoint")
    @classmethod
    def reject_ambiguous_entrypoint(cls, value: str) -> str:
        if "\\" in value or value.startswith(("/", "\\")):
            raise ValueError("plugin entrypoint must be a logical reference, not a filesystem path")
        return value


class PluginInspection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    plugin_id: str
    current: PluginRevision | None = None
    history: tuple[PluginRevision, ...] = ()
