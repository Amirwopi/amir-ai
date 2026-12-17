"""Typed, provider-independent contracts for deterministic verification."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

VERIFICATION_ENGINE_NAME = "amir-ai.verification"
VERIFICATION_ENGINE_VERSION = "1.0"

_HASH_DIGEST_LENGTHS: dict[str, int] = {
    "md5": 32,
    "sha1": 40,
    "sha256": 64,
    "sha384": 96,
    "sha512": 128,
}


class VerificationStatus(StrEnum):
    """Deterministic verification outcome."""

    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"
    ERROR = "ERROR"


class VerificationBudget(BaseModel):
    """Bounds applied to one verification call or one verify_all batch."""

    model_config = ConfigDict(extra="forbid")

    timeout_seconds: float = Field(default=5.0, gt=0)
    max_bytes_read: int = Field(default=8 * 1024 * 1024, ge=1)


class VerificationEvidence(BaseModel):
    """Structured observation supporting a verification result."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    kind: str = Field(min_length=1)
    source: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    data: dict[str, Any] = Field(default_factory=dict)
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class VerificationProvenance(BaseModel):
    """Identifies how, where, and by which engine a result was produced."""

    model_config = ConfigDict(extra="forbid")

    verifier: str = Field(default=VERIFICATION_ENGINE_NAME, min_length=1)
    verifier_version: str = Field(default=VERIFICATION_ENGINE_VERSION, min_length=1)
    rule_id: str = Field(min_length=1)
    rule_kind: str = Field(min_length=1)
    evaluated_at: datetime
    workspace_root: str = Field(min_length=1)
    runner: str | None = None


class VerificationResult(BaseModel):
    """Typed outcome of evaluating one verification rule."""

    model_config = ConfigDict(extra="forbid")

    result_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    rule_id: str = Field(min_length=1)
    rule_kind: str = Field(min_length=1)
    status: VerificationStatus
    summary: str = Field(min_length=1)
    evidence: list[VerificationEvidence] = Field(default_factory=list)
    provenance: VerificationProvenance
    started_at: datetime
    finished_at: datetime
    duration_ms: float = Field(ge=0)


class ProcessRequest(BaseModel):
    """Explicit process request handed to an injected runner."""

    model_config = ConfigDict(extra="forbid")

    command: list[str] = Field(min_length=1)
    cwd: str = Field(min_length=1)
    timeout_seconds: float = Field(gt=0)


class ProcessResult(BaseModel):
    """Outcome reported by an injected process runner."""

    model_config = ConfigDict(extra="forbid")

    exit_code: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    duration_ms: float | None = Field(default=None, ge=0)


def normalize_relative_path(value: str) -> str:
    """Normalize a workspace-relative path and reject absolute or parent escapes."""

    if "\x00" in value:
        raise ValueError("path must not contain null bytes")
    stripped = value.strip()
    if not stripped:
        raise ValueError("path must not be empty")
    normalized = stripped.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError("path must be relative to the workspace root")
    parts = PurePosixPath(normalized).parts
    if any(part == ".." for part in parts):
        raise ValueError("path must not traverse above its base directory")
    return normalized


RelativePath = Annotated[str, AfterValidator(normalize_relative_path)]


def _validate_json_pointer(pointer: str) -> str:
    if pointer == "":
        return pointer
    if not pointer.startswith("/"):
        raise ValueError("JSON pointer must be empty or start with '/'")
    if re.search(r"~(?![01])", pointer):
        raise ValueError("invalid JSON pointer escape; use ~0 or ~1")
    return pointer


class FileExistsRule(BaseModel):
    """Check whether a path is (or is not) a regular file."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    kind: Literal["file_exists"] = "file_exists"
    path: RelativePath
    expected: bool = True


class FileContentRule(BaseModel):
    """Compare UTF-8 file text using exact, substring, or regex matching."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    kind: Literal["file_content"] = "file_content"
    path: RelativePath
    expected: str
    match: Literal["exact", "contains", "regex"] = "exact"
    case_sensitive: bool = True

    @model_validator(mode="after")
    def _validate_regex(self) -> Self:
        if self.match == "regex":
            try:
                re.compile(self.expected)
            except re.error as exc:
                raise ValueError(f"invalid regular expression: {exc}") from exc
        return self


class FileHashRule(BaseModel):
    """Compare a file digest against an expected lowercase or uppercase hex digest."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    kind: Literal["file_hash"] = "file_hash"
    path: RelativePath
    algorithm: Literal["md5", "sha1", "sha256", "sha384", "sha512"] = "sha256"
    expected_digest: str = Field(min_length=1)

    @field_validator("expected_digest")
    @classmethod
    def _normalize_digest(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[0-9a-f]+", normalized):
            raise ValueError("expected_digest must be hexadecimal")
        return normalized

    @model_validator(mode="after")
    def _validate_digest_length(self) -> Self:
        expected_length = _HASH_DIGEST_LENGTHS[self.algorithm]
        if len(self.expected_digest) != expected_length:
            raise ValueError(
                f"{self.algorithm} digest must contain {expected_length} hex characters"
            )
        return self


class DirectoryStructureRule(BaseModel):
    """Check required, forbidden, and optionally exact top-level entries."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    kind: Literal["directory_structure"] = "directory_structure"
    root: RelativePath = "."
    required_files: list[RelativePath] = Field(default_factory=list)
    required_directories: list[RelativePath] = Field(default_factory=list)
    forbidden_paths: list[RelativePath] = Field(default_factory=list)
    exact_top_level: bool = False


class ProcessExitCodeRule(BaseModel):
    """Verify process exit codes through an explicitly injected runner."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    kind: Literal["process_exit_code"] = "process_exit_code"
    command: list[str] = Field(min_length=1)
    cwd: RelativePath = "."
    expected_exit_codes: list[int] = Field(default_factory=lambda: [0], min_length=1)
    timeout_seconds: float | None = Field(default=None, gt=0)

    @field_validator("command")
    @classmethod
    def _validate_command(cls, command: list[str]) -> list[str]:
        if any(not token or "\x00" in token for token in command):
            raise ValueError("command tokens must be non-empty and contain no null bytes")
        return command


class StructuredDataRule(BaseModel):
    """Validate JSON/TOML parsing, root type, and JSON Pointer expectations."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    kind: Literal["structured_data"] = "structured_data"
    path: RelativePath
    format: Literal["json", "toml"] = "json"
    root_type: (
        Literal["object", "array", "string", "number", "integer", "boolean", "null"] | None
    ) = None
    required_pointers: list[str] = Field(default_factory=list)
    expected_values: dict[str, Any] = Field(default_factory=dict)

    @field_validator("required_pointers")
    @classmethod
    def _validate_required_pointers(cls, pointers: list[str]) -> list[str]:
        return [_validate_json_pointer(pointer) for pointer in pointers]

    @field_validator("expected_values")
    @classmethod
    def _validate_expected_values(cls, values: dict[str, Any]) -> dict[str, Any]:
        for pointer, expected in values.items():
            _validate_json_pointer(pointer)
            try:
                json.dumps(expected, allow_nan=False, sort_keys=True)
            except (TypeError, ValueError) as exc:
                raise ValueError("expected_values must be JSON-serializable") from exc
        return values


class ExpectedOutputRule(BaseModel):
    """Compare a supplied output value with an expected string or JSON value."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(min_length=1)
    kind: Literal["expected_output"] = "expected_output"
    source_key: str = Field(min_length=1)
    expected: Any
    comparison: Literal["exact", "contains", "json_equal"] = "exact"

    @field_validator("source_key")
    @classmethod
    def _validate_source_key(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("source_key must not be blank")
        return normalized

    @model_validator(mode="after")
    def _validate_expected(self) -> Self:
        if self.comparison in ("exact", "contains") and not isinstance(self.expected, str):
            raise ValueError(f"expected must be a string for {self.comparison} comparison")
        if self.comparison == "json_equal":
            try:
                json.dumps(self.expected, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError("expected must be JSON-serializable for json_equal") from exc
        return self


RULE_TYPES = (
    FileExistsRule,
    FileContentRule,
    FileHashRule,
    DirectoryStructureRule,
    ProcessExitCodeRule,
    StructuredDataRule,
    ExpectedOutputRule,
)

VerificationRule = Annotated[
    FileExistsRule
    | FileContentRule
    | FileHashRule
    | DirectoryStructureRule
    | ProcessExitCodeRule
    | StructuredDataRule
    | ExpectedOutputRule,
    Field(discriminator="kind"),
]

RULE_ADAPTER: TypeAdapter[VerificationRule] = TypeAdapter(VerificationRule)


def parse_rule(payload: VerificationRule | Mapping[str, Any]) -> VerificationRule:
    """Validate a typed rule or a raw mapping against the discriminated contract."""

    if isinstance(payload, RULE_TYPES):
        return payload
    return RULE_ADAPTER.validate_python(payload)
