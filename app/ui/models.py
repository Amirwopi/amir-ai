"""Framework-independent local UI view models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class UiLocale(str):
    EN = "en"
    FA = "fa"


class UiText(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    en: str
    fa: str


class UiDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    locale: Literal["en", "fa"] = "en"
    direction: Literal["ltr", "rtl"] = "ltr"
    title: UiText


class TaskCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_id: str
    objective: str
    status: str
    status_label: UiText
    updated_at: datetime
    session_id: str | None = None
    error: str | None = None


class MemoryCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    memory_id: str
    kind: str
    content: str
    score: float
    attribution: tuple[str, ...]


class ResearchCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    objective_id: str
    question: str
    source_count: int = Field(ge=0)
    evidence_count: int = Field(ge=0)
    citation_count: int = Field(ge=0)


class ToolView(BaseModel):
    """Actual-state projection of one registered tool contract."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    version: str
    description: str
    risk: str
    permissions: tuple[str, ...]
    requires_approval: bool
    timeout_ms: int


class PermissionView(BaseModel):
    """Actual-state projection of the enforced permission posture."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    registry_read_only: bool
    read_only_permissions: tuple[str, ...]
    approval_gated_tools: tuple[str, ...]
    api_loopback_only: bool
    api_bearer_auth_enabled: bool
    api_rate_limit: int
    labels: tuple[UiText, ...] = ()


class SystemView(BaseModel):
    """Actual-state projection of local system health and configuration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    api_host: str
    event_records: int = Field(ge=0)
    event_corrupt_records: int = Field(ge=0)
    event_truncated_tail: bool = False
    memory_records: int = Field(ge=0)
    checkpoint_count: int = Field(ge=0)
    health_label: UiText


class DashboardView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document: UiDocument
    tasks: tuple[TaskCard, ...]
    memories: tuple[MemoryCard, ...]
    research: tuple[ResearchCard, ...]
    tools: tuple[ToolView, ...] = ()
    permissions: PermissionView | None = None
    system: SystemView | None = None
    actual_state_only: bool = True


class ChatMessageView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["user", "assistant", "system"]
    content: str
    created_at: datetime
    pending: bool = False
    error: str | None = None


class ChatView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    document: UiDocument
    messages: tuple[ChatMessageView, ...]
    streaming: bool = False
    actual_state_only: bool = True


UiState = DashboardView | ChatView
AnyUiPayload = dict[str, Any]
