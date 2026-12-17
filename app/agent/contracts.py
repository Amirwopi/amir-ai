"""Typed contracts, budgets, and feature-detected compatibility helpers for Agent Core."""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.tasks import CheckpointRecord, TaskError, TaskStatus
from app.tools import ToolCallRequest, ToolError, ToolPermission, ToolStatus
from app.verification import VerificationResult, VerificationRule

STEP_ID_PATTERN = r"^[A-Za-z0-9_.-]+$"


class AgentErrorCode(StrEnum):
    """Canonical failure and fail-closed rejection categories for Agent Core."""

    INVALID_PLAN = "invalid_plan"
    INVALID_DAG = "invalid_dag"
    TOOL_NOT_ALLOWED = "tool_not_allowed"
    TOOL_NOT_FOUND = "tool_not_found"
    APPROVAL_REQUIRED = "approval_required"
    UNSUPPORTED_INFERENCE_PLANNING = "unsupported_inference_planning"
    INFERENCE_FAILED = "inference_failed"
    CLARIFICATION_REQUIRED = "clarification_required"
    BUDGET_EXCEEDED = "budget_exceeded"
    STEP_FAILED = "step_failed"
    VERIFICATION_FAILED = "verification_failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    OWNERSHIP_ERROR = "ownership_error"
    RECONCILIATION_REQUIRED = "reconciliation_required"
    INVALID_STATE = "invalid_state"
    INTERNAL_ERROR = "internal_error"


class AgentError(BaseModel):
    """Serializable error returned by planner, policy, executor, and AgentCore."""

    model_config = ConfigDict(extra="forbid")

    code: AgentErrorCode
    message: str = Field(min_length=1, max_length=2_000)
    step_id: str | None = None
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)

    def to_task_error(self) -> TaskError:
        return TaskError(
            error_type=self.code.value,
            message=self.message,
            step_id=self.step_id,
            retryable=self.retryable,
            details=dict(self.details),
        )


class AgentBudgets(BaseModel):
    """Explicit hard limits enforced across planning and execution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_steps: int = Field(default=16, ge=1, le=256)
    max_tool_calls: int = Field(default=32, ge=1, le=1024)
    max_verification_calls: int = Field(default=32, ge=1, le=1024)
    max_retries_per_step: int = Field(default=1, ge=0, le=10)
    max_total_retries: int = Field(default=3, ge=0, le=50)
    max_consecutive_failures: int = Field(default=3, ge=1, le=20)
    max_wall_time_seconds: float = Field(default=30.0, gt=0.0, le=3600.0)
    max_tool_output_bytes: int = Field(default=512 * 1024, ge=1)
    max_model_calls: int = Field(default=2, ge=0, le=32)


class BudgetUsage(BaseModel):
    """Observed resource usage for one task execution or resume run."""

    model_config = ConfigDict(extra="forbid")

    steps_executed: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    verification_calls: int = Field(default=0, ge=0)
    retries: int = Field(default=0, ge=0)
    consecutive_failures: int = Field(default=0, ge=0)
    tool_output_bytes: int = Field(default=0, ge=0)
    model_calls: int = Field(default=0, ge=0)
    elapsed_seconds: float = Field(default=0.0, ge=0.0)


class PlanStep(BaseModel):
    """One bounded step inside an explicit, validated execution DAG."""

    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1, max_length=128, pattern=STEP_ID_PATTERN)
    description: str = Field(default="", max_length=1_000)
    tool_name: str = Field(min_length=1, max_length=128)
    tool_version: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    repeatable: bool = True
    timeout_ms: int | None = Field(default=None, ge=1)
    verification_rules: list[VerificationRule] = Field(default_factory=list)
    verification_inputs_from_result: dict[str, str] = Field(default_factory=dict)
    required_permissions: list[ToolPermission] = Field(default_factory=list)
    operation_id: str | None = Field(default=None, min_length=1, max_length=128)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("depends_on")
    @classmethod
    def _validate_unique_dependencies(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        for item in value:
            if not item:
                raise ValueError("dependency step_id must be non-empty")
            if item in seen:
                raise ValueError(f"duplicate dependency '{item}'")
            seen.add(item)
        return value


class ExecutionPlan(BaseModel):
    """Versioned explicit execution plan owned by the application."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=1, ge=1)
    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1, max_length=128)
    objective: str = Field(min_length=1, max_length=4_000)
    steps: list[PlanStep] = Field(min_length=1)
    final_verification: list[VerificationRule] = Field(default_factory=list)
    success_criteria: list[str] = Field(default_factory=list)
    approved: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class IntentAnalysisResult(BaseModel):
    """Typed outcome of analyzing an objective before planning."""

    model_config = ConfigDict(extra="forbid")

    supported: bool
    requires_clarification: bool = False
    clarification_questions: list[str] = Field(default_factory=list)
    objective: str
    explicit_plan_supplied: bool = False
    error: AgentError | None = None


class PlanningResult(BaseModel):
    """Typed outcome of deterministic validation or bounded provider JSON planning."""

    model_config = ConfigDict(extra="forbid")

    succeeded: bool
    plan: ExecutionPlan | None = None
    ordered_step_ids: list[str] = Field(default_factory=list)
    source: Literal["explicit", "provider_json", "unsupported"]
    error: AgentError | None = None


class AgentPreparationResult(BaseModel):
    """Analysis/planning result before any tool execution is authorized."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    analysis: IntentAnalysisResult
    planning: PlanningResult | None = None


class StepExecutionRecord(BaseModel):
    """Captured tool, audit, and verification state for one completed or failed step."""

    model_config = ConfigDict(extra="forbid")

    step_id: str
    tool_name: str
    call_id: str | None = None
    operation_id: str | None = None
    idempotency_key: str | None = None
    attempts: int = Field(default=0, ge=0)
    tool_status: ToolStatus | None = None
    tool_result: dict[str, Any] | None = None
    tool_error: ToolError | None = None
    audit_event_id: str | None = None
    verification_results: list[VerificationResult] = Field(default_factory=list)
    succeeded: bool = False
    error: AgentError | None = None


class AgentRunResult(BaseModel):
    """Typed final outcome returned by AgentCore lifecycle methods."""

    model_config = ConfigDict(extra="forbid")

    task_id: str
    status: TaskStatus
    succeeded: bool
    owner_id: str | None = None
    plan_id: str | None = None
    completed_step_ids: list[str] = Field(default_factory=list)
    step_results: dict[str, StepExecutionRecord] = Field(default_factory=dict)
    final_verification_results: list[VerificationResult] = Field(default_factory=list)
    budget_usage: BudgetUsage = Field(default_factory=BudgetUsage)
    error: AgentError | None = None
    clarification: IntentAnalysisResult | None = None
    checkpoint_id: str | None = None
    reconciliation_required: bool = False


class AgentPolicyError(ValueError):
    """Raised internally or by policy checks with a typed AgentError."""

    def __init__(self, error: AgentError) -> None:
        self.error = error
        super().__init__(error.message)


def build_tool_call_request(
    *,
    tool_name: str,
    tool_version: str | None,
    arguments: dict[str, Any],
    call_id: str,
    timeout_ms: int | None,
    task_id: str,
    correlation_id: str | None,
    causation_id: str | None,
    session_id: str | None,
    operation_id: str | None = None,
    idempotency_key: str | None = None,
) -> ToolCallRequest:
    """Construct ToolCallRequest while feature-detecting future operation fields."""

    kwargs: dict[str, Any] = {
        "tool_name": tool_name,
        "tool_version": tool_version,
        "arguments": arguments,
        "call_id": call_id,
        "timeout_ms": timeout_ms,
        "task_id": task_id,
        "correlation_id": correlation_id,
        "causation_id": causation_id,
        "session_id": session_id,
    }
    if operation_id is not None and "operation_id" in ToolCallRequest.model_fields:
        kwargs["operation_id"] = operation_id
    if idempotency_key is not None and "idempotency_key" in ToolCallRequest.model_fields:
        kwargs["idempotency_key"] = idempotency_key
    return ToolCallRequest(**kwargs)


def build_checkpoint_record(
    *,
    task_id: str,
    last_completed_step_id: str | None,
    pending_step_ids: list[str],
    active_step_id: str | None,
    active_step_repeatable: bool,
    completed_outputs: dict[str, Any],
    recovery_notes: list[str],
    operation_id: str | None = None,
    idempotency_key: str | None = None,
    completed_operation_ids: dict[str, str] | None = None,
    completed_idempotency_keys: dict[str, str] | None = None,
    budget_usage: dict[str, Any] | None = None,
) -> CheckpointRecord:
    """Construct CheckpointRecord while feature-detecting future operation fields."""

    kwargs: dict[str, Any] = {
        "task_id": task_id,
        "last_completed_step_id": last_completed_step_id,
        "pending_step_ids": pending_step_ids,
        "active_step_id": active_step_id,
        "active_step_repeatable": active_step_repeatable,
        "completed_outputs": completed_outputs,
        "recovery_notes": recovery_notes,
        "completed_operation_ids": completed_operation_ids or {},
        "completed_idempotency_keys": completed_idempotency_keys or {},
        "budget_usage": budget_usage or {},
    }
    if operation_id is not None and "active_operation_id" in CheckpointRecord.model_fields:
        kwargs["active_operation_id"] = operation_id
    if idempotency_key is not None and "active_idempotency_key" in CheckpointRecord.model_fields:
        kwargs["active_idempotency_key"] = idempotency_key
    return CheckpointRecord(**kwargs)
