"""Model-independent canonical action contracts for application-owned tools."""

from __future__ import annotations

import time
import uuid
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TOOL_NAME_PATTERN = r"^[a-z][a-z0-9_.-]{0,63}$"
TOOL_VERSION_PATTERN = r"^\d+\.\d+\.\d+$"


class ToolRisk(StrEnum):
    """Coarse risk classification used by policy and future approval gates."""

    READ_ONLY = "read_only"
    LOCAL_WRITE = "local_write"
    NETWORK = "network"
    DESTRUCTIVE = "destructive"
    EXTERNAL_SIDE_EFFECT = "external_side_effect"


class ToolPermission(StrEnum):
    """Capabilities a tool contract must declare before registration."""

    FILESYSTEM_READ = "filesystem.read"
    MEMORY_READ = "memory.read"
    FILESYSTEM_WRITE = "filesystem.write"
    PROCESS_EXECUTE = "process.execute"
    NETWORK_ACCESS = "network.access"


READ_ONLY_PERMISSIONS: frozenset[ToolPermission] = frozenset(
    {ToolPermission.FILESYSTEM_READ, ToolPermission.MEMORY_READ}
)


class ToolErrorCode(StrEnum):
    """Canonical, provider-independent tool failure categories."""

    INVALID_REQUEST = "invalid_request"
    TOOL_NOT_FOUND = "tool_not_found"
    TOOL_VERSION_MISMATCH = "tool_version_mismatch"
    INVALID_ARGUMENTS = "invalid_arguments"
    PERMISSION_DENIED = "permission_denied"
    PATH_NOT_ALLOWED = "path_not_allowed"
    PATH_TRAVERSAL = "path_traversal"
    SYMLINK_ESCAPE = "symlink_escape"
    INVALID_PATH = "invalid_path"
    NOT_FOUND = "not_found"
    NOT_A_FILE = "not_a_file"
    NOT_A_DIRECTORY = "not_a_directory"
    INVALID_ENCODING = "invalid_encoding"
    IO_ERROR = "io_error"
    OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"
    TIMEOUT = "timeout"
    INTERNAL_ERROR = "internal_error"
    IDEMPOTENCY_REPLAY = "idempotency_replay"


FRAMEWORK_ERROR_CODES: frozenset[ToolErrorCode] = frozenset(
    {
        ToolErrorCode.INVALID_REQUEST,
        ToolErrorCode.TOOL_NOT_FOUND,
        ToolErrorCode.TOOL_VERSION_MISMATCH,
        ToolErrorCode.INVALID_ARGUMENTS,
        ToolErrorCode.PERMISSION_DENIED,
        ToolErrorCode.OUTPUT_LIMIT_EXCEEDED,
        ToolErrorCode.TIMEOUT,
        ToolErrorCode.INTERNAL_ERROR,
        ToolErrorCode.IDEMPOTENCY_REPLAY,
    }
)


class ToolLimits(BaseModel):
    """Hard per-invocation resource bounds declared by a tool contract."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    timeout_ms: int = Field(default=5_000, ge=1, le=60_000)
    max_output_bytes: int = Field(default=65_536, ge=1, le=1_048_576)


class ToolError(BaseModel):
    """Typed, serializable tool failure."""

    model_config = ConfigDict(extra="forbid")

    code: ToolErrorCode
    message: str = Field(min_length=1, max_length=2_000)
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class ToolExecutionError(Exception):
    """Internal control-flow exception used by handlers to return a typed error."""

    def __init__(
        self,
        code: ToolErrorCode,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.error = ToolError(
            code=code,
            message=message,
            retryable=retryable,
            details=dict(details or {}),
        )
        super().__init__(message)


class ToolContract(BaseModel):
    """Canonical action definition shared by registry, policy, and discovery.

    Contracts are independent of any model provider and carry typed argument and
    result models, declared error codes, hard resource limits, permissions, and
    risk metadata.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, arbitrary_types_allowed=True)

    name: str = Field(pattern=TOOL_NAME_PATTERN)
    version: str = Field(pattern=TOOL_VERSION_PATTERN)
    description: str = Field(min_length=1, max_length=2_000)
    args_model: type[BaseModel]
    result_model: type[BaseModel]
    error_codes: frozenset[ToolErrorCode] = Field(default_factory=frozenset)
    limits: ToolLimits = Field(default_factory=ToolLimits)
    permissions: frozenset[ToolPermission] = Field(default_factory=frozenset)
    risk: ToolRisk
    requires_approval: bool = False

    @field_validator("args_model", "result_model")
    @classmethod
    def _must_be_pydantic_model(cls, value: type[BaseModel]) -> type[BaseModel]:
        if not isinstance(value, type) or not issubclass(value, BaseModel):
            raise ValueError("tool contract types must be Pydantic BaseModel subclasses")
        return value

    @model_validator(mode="after")
    def _validate_policy_invariants(self) -> ToolContract:
        if self.risk is not ToolRisk.READ_ONLY and not self.requires_approval:
            raise ValueError("non-read-only tools must require explicit approval")
        if self.risk is ToolRisk.READ_ONLY and not (self.permissions <= READ_ONLY_PERMISSIONS):
            raise ValueError("read-only tools may only declare read-only permissions")
        return self

    def describe(self) -> ToolDescriptor:
        return ToolDescriptor(
            name=self.name,
            version=self.version,
            description=self.description,
            args_schema=self.args_model.model_json_schema(),
            result_schema=self.result_model.model_json_schema(),
            error_codes=tuple(sorted(self.error_codes, key=lambda item: item.value)),
            limits=self.limits,
            permissions=tuple(sorted(self.permissions, key=lambda item: item.value)),
            risk=self.risk,
            requires_approval=self.requires_approval,
        )


class ToolDescriptor(BaseModel):
    """Serializable discovery record for one registered tool contract."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    version: str
    description: str
    args_schema: dict[str, Any]
    result_schema: dict[str, Any]
    error_codes: tuple[ToolErrorCode, ...]
    limits: ToolLimits
    permissions: tuple[ToolPermission, ...]
    risk: ToolRisk
    requires_approval: bool


class ToolCallRequest(BaseModel):
    """Canonical model-independent invocation request."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=128)
    tool_version: str | None = Field(default=None, pattern=TOOL_VERSION_PATTERN)
    arguments: dict[str, Any] = Field(default_factory=dict)
    call_id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1, max_length=128)
    timeout_ms: int | None = Field(default=None, ge=1)
    task_id: str | None = Field(default=None, max_length=200)
    correlation_id: str | None = Field(default=None, max_length=200)
    causation_id: str | None = Field(default=None, max_length=200)
    session_id: str | None = Field(default=None, max_length=200)
    operation_id: str | None = Field(default=None, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=200)


class ToolStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class ToolResult(BaseModel):
    """Canonical result envelope returned for both successful and failed calls."""

    model_config = ConfigDict(extra="forbid")

    call_id: str
    tool_name: str
    tool_version: str | None = None
    status: ToolStatus
    result: dict[str, Any] | None = None
    error: ToolError | None = None
    duration_ms: int = Field(default=0, ge=0)
    output_bytes: int = Field(default=0, ge=0)
    audit_event_id: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.status is ToolStatus.SUCCEEDED


class ToolContext(BaseModel):
    """Per-invocation deadline and limits passed to tool handlers."""

    model_config = ConfigDict(extra="forbid", frozen=True, arbitrary_types_allowed=True)

    deadline_monotonic: float
    limits: ToolLimits

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline_monotonic - time.monotonic())

    def check_deadline(self) -> None:
        if time.monotonic() >= self.deadline_monotonic:
            raise ToolExecutionError(
                ToolErrorCode.TIMEOUT,
                "tool execution exceeded its timeout",
            )


class ToolHandler(Protocol):
    """Executable adapter bound to one canonical ToolContract."""

    def __call__(self, arguments: BaseModel, context: ToolContext) -> BaseModel: ...
