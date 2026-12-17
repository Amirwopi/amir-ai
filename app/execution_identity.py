"""Deterministic operation identity and canonical persistence-boundary rules."""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Any


class BoundaryState(StrEnum):
    CONSISTENT = "consistent"
    EVENT_BEFORE_CHECKPOINT = "event_before_checkpoint"
    CHECKPOINT_BEFORE_EVENT = "checkpoint_before_event"
    INTERRUPTED = "interrupted"
    REQUIRES_RECONCILIATION = "requires_reconciliation"


def operation_id(task_id: str, plan_id: str, step_id: str, attempt: int) -> str:
    """Return a stable operation identity for one step attempt."""

    if attempt < 1:
        raise ValueError("attempt must be at least one")
    return f"{task_id}:{plan_id}:{step_id}:attempt-{attempt}"


def idempotency_key(task_id: str, plan_id: str, step_id: str, inputs: dict[str, Any]) -> str:
    """Return a stable key for the logical step, independent of attempt number."""

    canonical = json.dumps(inputs, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(f"{task_id}:{plan_id}:{step_id}:{canonical}".encode()).hexdigest()
    return digest[:32]


def classify_boundary(
    *,
    event_recorded: bool,
    checkpoint_recorded: bool,
    operation_interrupted: bool = False,
    repeatable: bool = False,
) -> BoundaryState:
    """Classify a step boundary conservatively without claiming success."""

    if operation_interrupted:
        return BoundaryState.CONSISTENT if repeatable else BoundaryState.REQUIRES_RECONCILIATION
    if event_recorded and checkpoint_recorded:
        return BoundaryState.CONSISTENT
    if event_recorded:
        return BoundaryState.EVENT_BEFORE_CHECKPOINT
    if checkpoint_recorded:
        return BoundaryState.CHECKPOINT_BEFORE_EVENT
    return BoundaryState.INTERRUPTED
