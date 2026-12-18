"""Typed local API request, response, and security contracts."""

from __future__ import annotations

import ipaddress
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.inference import ChatMessage


class ApiConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    bearer_token: str | None = None
    requests_per_window: int = Field(default=60, ge=1, le=10_000)
    window_seconds: float = Field(default=60.0, gt=0.0, le=3_600.0)
    max_concurrent_connections: int = Field(default=16, ge=1, le=256)

    @field_validator("host")
    @classmethod
    def validate_loopback(cls, value: str) -> str:
        try:
            address = ipaddress.ip_address(value)
        except ValueError as exc:
            raise ValueError("API host must be a valid IP address") from exc
        if not address.is_loopback:
            raise ValueError("local API host must be loopback")
        return value

    @field_validator("bearer_token")
    @classmethod
    def normalize_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective: str = Field(min_length=1, max_length=20_000)
    success_criteria: tuple[str, ...] = ()
    task_id: str | None = None
    session_id: str | None = None


class TaskGetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1)


class TaskListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=100, ge=1, le=500)


class MemoryQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exact_content: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    kind: str | None = None
    user_id: str | None = None
    session_id: str | None = None
    limit: int = Field(default=50, ge=1, le=1_000)


class ResearchObjectiveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=20_000)
    scope: tuple[str, ...] = ()
    max_sources: int = Field(default=20, ge=1, le=1_000)
    max_content_bytes: int = Field(default=1_000_000, ge=1_024, le=50_000_000)


class ResearchListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=50, ge=1, le=200)


class ResearchDetailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective_id: str = Field(min_length=1, max_length=256)
    source_limit: int = Field(default=50, ge=1, le=500)
    evidence_limit: int = Field(default=50, ge=1, le=500)
    citation_limit: int = Field(default=100, ge=1, le=1_000)
    run_limit: int = Field(default=50, ge=1, le=500)


class ChatStreamRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: tuple[ChatMessage, ...] = Field(min_length=1, max_length=100)
    max_chunks: int = Field(default=256, ge=1, le=10_000)
    max_bytes: int = Field(default=1_000_000, ge=1, le=10_000_000)


class ApiStreamChunk(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request_id: str
    sequence: int = Field(ge=0)
    text: str = ""
    done: bool = False
    error: str | None = None


class ToolLookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=256)
    version: str | None = None


class ToolValidateRequest(ToolLookupRequest):
    arguments: dict[str, Any] = Field(default_factory=dict)


class QueueJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=256)


class InterventionResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intervention_id: str = Field(min_length=1, max_length=256)
    operator: str = Field(min_length=1, max_length=128)
    note: str = Field(default="", max_length=10_000)
    resolve: bool = True


class ApiRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: Literal[
        "health",
        "tasks.create",
        "tasks.get",
        "tasks.list",
        "tasks.history",
        "memory.query",
        "memory.inspect",
        "research.objective.create",
        "research.objectives.list",
        "research.objective.detail",
        "diagnostics",
        "models",
        "configuration",
        "chat.stream",
        "tools.list",
        "tools.describe",
        "tools.validate",
        "autonomy.reconcile",
        "autonomy.requeue",
        "autonomy.interventions.list",
        "autonomy.interventions.decide",
        "system.restart_recovery",
        "system.status",
    ]
    payload: dict[str, Any] = Field(default_factory=dict)
    client_id: str = Field(default="local", min_length=1, max_length=256)
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    bearer_token: str | None = None


class ApiResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    status_code: int = Field(ge=100, le=599)
    body: Any
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
