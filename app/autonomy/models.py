"""Explicit autonomy policy contracts with fail-closed decisions."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AutonomyLevel(StrEnum):
    OBSERVE = "observe"
    SUGGEST = "suggest"
    APPROVAL_REQUIRED = "approval_required"
    BOUNDED_EXECUTE = "bounded_execute"


class ActionClass(StrEnum):
    READ_ONLY = "read_only"
    WRITE = "write"
    DESTRUCTIVE = "destructive"
    NETWORK = "network"
    EXTERNAL_SIDE_EFFECT = "external_side_effect"


class AutonomyPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: AutonomyLevel = AutonomyLevel.OBSERVE
    prohibited_actions: frozenset[ActionClass] = frozenset(
        {ActionClass.DESTRUCTIVE, ActionClass.EXTERNAL_SIDE_EFFECT}
    )
    approval_required_for: frozenset[ActionClass] = frozenset(
        {ActionClass.WRITE, ActionClass.NETWORK}
    )
    global_pause: bool = False
    max_concurrent_tasks: int = Field(default=1, ge=1, le=100)


class AutonomyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1)
    action: ActionClass
    approval_granted: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class AutonomyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed: bool
    requires_approval: bool = False
    escalated: bool = False
    reason: str
    policy_level: AutonomyLevel
