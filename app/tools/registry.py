"""Read-only tool registry with contract validation and canonical audit events."""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.observability import get_logger, redact_sensitive
from app.persistence import EventStore

from .contracts import (
    FRAMEWORK_ERROR_CODES,
    READ_ONLY_PERMISSIONS,
    ToolCallRequest,
    ToolContext,
    ToolContract,
    ToolDescriptor,
    ToolError,
    ToolErrorCode,
    ToolExecutionError,
    ToolHandler,
    ToolResult,
    ToolRisk,
    ToolStatus,
)

AUDIT_EVENT_TYPE = "tool.invocation"


class ToolRegistrationError(ValueError):
    """A tool contract could not be registered."""


class ToolContractPolicyError(ToolRegistrationError):
    """A tool contract violates the read-only registry safety policy."""


class ToolNotFoundError(LookupError):
    """No tool with the requested name is registered."""


class ToolVersionMismatchError(LookupError):
    """The requested tool name exists but not at the requested version."""


@dataclass(frozen=True)
class _RegisteredTool:
    contract: ToolContract
    handler: ToolHandler


def _version_key(version: str) -> tuple[int, int, int]:
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


class ToolRegistry:
    """Application-owned discovery, validation, and audited invocation boundary.

    The registry is intentionally read-only: registration rejects tools that
    declare write, process, network, destructive, or approval-gated behavior.
    Every call through ``invoke`` appends exactly one canonical audit event to
    the shared ``EventStore``, including unknown, malformed, failed, and timed
    out invocations.
    """

    def __init__(self, events: EventStore) -> None:
        self.events = events
        self._tools: dict[tuple[str, str], _RegisteredTool] = {}
        self._lock = threading.RLock()
        self.logger = get_logger("tools")

    def register(self, contract: ToolContract, handler: ToolHandler) -> None:
        if not isinstance(contract, ToolContract):
            raise TypeError("contract must be a ToolContract")
        if not callable(handler):
            raise TypeError("handler must be callable")
        if contract.risk is not ToolRisk.READ_ONLY:
            raise ToolContractPolicyError(
                f"read-only registry rejected tool '{contract.name}' "
                f"with risk '{contract.risk.value}'"
            )
        disallowed = contract.permissions - READ_ONLY_PERMISSIONS
        if disallowed:
            names = ", ".join(sorted(permission.value for permission in disallowed))
            raise ToolContractPolicyError(
                f"read-only registry rejected tool '{contract.name}' with permissions: {names}"
            )
        if contract.requires_approval:
            raise ToolContractPolicyError(
                f"read-only registry cannot enforce approval-gated tool '{contract.name}'"
            )
        key = (contract.name, contract.version)
        with self._lock:
            if key in self._tools:
                raise ToolRegistrationError(
                    f"tool already registered: {contract.name}@{contract.version}"
                )
            self._tools[key] = _RegisteredTool(contract=contract, handler=handler)

    def list_tools(self) -> list[ToolDescriptor]:
        """Return deterministic discovery metadata for every registered tool."""

        with self._lock:
            entries = sorted(
                self._tools.values(),
                key=lambda item: (item.contract.name, _version_key(item.contract.version)),
            )
        return [entry.contract.describe() for entry in entries]

    def describe(self, name: str, version: str | None = None) -> ToolDescriptor:
        """Return discovery metadata for one resolved tool."""

        return self._resolve(name, version).contract.describe()

    def validate_arguments(
        self, name: str, arguments: Mapping[str, Any], version: str | None = None
    ) -> ToolDescriptor:
        """Validate arguments against a registered contract without executing it."""

        registered = self._resolve(name, version)
        registered.contract.args_model.model_validate(arguments)
        return registered.contract.describe()

    def _resolve(self, name: str, version: str | None) -> _RegisteredTool:
        with self._lock:
            if version is not None:
                exact = self._tools.get((name, version))
                if exact is not None:
                    return exact
                if any(tool_name == name for tool_name, _ in self._tools):
                    raise ToolVersionMismatchError(
                        f"tool '{name}' version '{version}' is not registered"
                    )
                raise ToolNotFoundError(f"tool '{name}' is not registered")
            matches = [entry for (tool_name, _), entry in self._tools.items() if tool_name == name]
        if not matches:
            raise ToolNotFoundError(f"tool '{name}' is not registered")
        return max(matches, key=lambda entry: _version_key(entry.contract.version))

    def has_successful_idempotency(self, task_id: str, idempotency_key: str) -> bool:
        """Check canonical audit history for a previously successful logical call."""

        return any(
            event.event_type == AUDIT_EVENT_TYPE
            and event.task_id == task_id
            and event.payload.get("idempotency_key") == idempotency_key
            and event.payload.get("status") == ToolStatus.SUCCEEDED.value
            for event in self.events.iter_records()
        )

    def invoke(self, request: ToolCallRequest | Mapping[str, Any]) -> ToolResult:
        """Validate and execute one tool call, always emitting an audit event."""

        started = time.monotonic()
        raw = request if isinstance(request, Mapping) else None
        try:
            parsed = (
                request
                if isinstance(request, ToolCallRequest)
                else ToolCallRequest.model_validate(request)
            )
        except (ValidationError, TypeError, ValueError) as exc:
            message = (
                _format_validation_error(exc)
                if isinstance(exc, ValidationError)
                else "tool request must be a ToolCallRequest or mapping"
            )
            return self._finish(
                call_id=_extract_str(raw, "call_id") or str(uuid.uuid4()),
                tool_name=_extract_str(raw, "tool_name") or "unknown",
                requested_version=_extract_str(raw, "tool_version"),
                resolved_version=None,
                contract=None,
                arguments={},
                status=ToolStatus.FAILED,
                result_payload=None,
                error=ToolError(code=ToolErrorCode.INVALID_REQUEST, message=message),
                output_bytes=0,
                started=started,
                timeout_ms=None,
                task_id=_extract_str(raw, "task_id"),
                correlation_id=_extract_str(raw, "correlation_id"),
                causation_id=_extract_str(raw, "causation_id"),
                session_id=_extract_str(raw, "session_id"),
                operation_id=_extract_str(raw, "operation_id"),
                idempotency_key=_extract_str(raw, "idempotency_key"),
            )

        try:
            registered = self._resolve(parsed.tool_name, parsed.tool_version)
        except ToolNotFoundError:
            error = ToolError(
                code=ToolErrorCode.TOOL_NOT_FOUND,
                message=f"tool '{parsed.tool_name}' is not registered",
            )
            return self._finish_parsed(
                parsed, status=ToolStatus.FAILED, error=error, started=started
            )
        except ToolVersionMismatchError:
            error = ToolError(
                code=ToolErrorCode.TOOL_VERSION_MISMATCH,
                message=(
                    f"tool '{parsed.tool_name}' version '{parsed.tool_version}' is not registered"
                ),
            )
            return self._finish_parsed(
                parsed, status=ToolStatus.FAILED, error=error, started=started
            )

        contract = registered.contract
        if (
            parsed.task_id
            and parsed.idempotency_key
            and self.has_successful_idempotency(parsed.task_id, parsed.idempotency_key)
        ):
            error = ToolError(
                code=ToolErrorCode.IDEMPOTENCY_REPLAY,
                message="successful operation already exists for this idempotency key",
            )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                started=started,
            )
        if parsed.timeout_ms is not None and parsed.timeout_ms > contract.limits.timeout_ms:
            error = ToolError(
                code=ToolErrorCode.INVALID_REQUEST,
                message=(
                    f"timeout_ms {parsed.timeout_ms} exceeds tool limit "
                    f"{contract.limits.timeout_ms}"
                ),
            )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                started=started,
                timeout_ms=contract.limits.timeout_ms,
            )
        effective_timeout_ms = parsed.timeout_ms or contract.limits.timeout_ms

        try:
            validated_arguments = contract.args_model.model_validate(parsed.arguments)
        except ValidationError as exc:
            error = ToolError(
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message=_format_validation_error(exc),
            )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                started=started,
                timeout_ms=effective_timeout_ms,
            )

        deadline = time.monotonic() + (effective_timeout_ms / 1000.0)
        context = ToolContext(deadline_monotonic=deadline, limits=contract.limits)
        holder: dict[str, Any] = {}

        def _execute() -> None:
            try:
                holder["result"] = registered.handler(validated_arguments, context)
            except Exception as exc:  # noqa: BLE001 - mapped into canonical tool errors
                holder["exception"] = exc

        worker = threading.Thread(target=_execute, name=f"tool-{contract.name}", daemon=True)
        worker.start()
        worker.join(effective_timeout_ms / 1000.0)
        if worker.is_alive():
            error = ToolError(
                code=ToolErrorCode.TIMEOUT,
                message=f"tool '{contract.name}' timed out after {effective_timeout_ms} ms",
                retryable=True,
            )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                started=started,
                timeout_ms=effective_timeout_ms,
            )

        if "exception" in holder:
            exception = holder["exception"]
            if isinstance(exception, ToolExecutionError):
                error = exception.error
                if (
                    error.code not in contract.error_codes
                    and error.code not in FRAMEWORK_ERROR_CODES
                ):
                    error = ToolError(
                        code=ToolErrorCode.INTERNAL_ERROR,
                        message=(
                            f"tool '{contract.name}' raised undeclared error code "
                            f"'{error.code.value}'"
                        ),
                    )
            else:
                self.logger.debug(
                    "tool handler raised an unexpected exception",
                    extra={
                        "event_name": "tool.execution_error",
                        "structured": {
                            "tool_name": contract.name,
                            "exception_type": type(exception).__name__,
                        },
                    },
                )
                error = ToolError(
                    code=ToolErrorCode.INTERNAL_ERROR,
                    message="tool execution failed unexpectedly",
                )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                started=started,
                timeout_ms=effective_timeout_ms,
            )

        result_object = holder.get("result")
        if not isinstance(result_object, contract.result_model):
            error = ToolError(
                code=ToolErrorCode.INTERNAL_ERROR,
                message="tool handler returned an invalid result type",
            )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                started=started,
                timeout_ms=effective_timeout_ms,
            )

        try:
            result_payload = result_object.model_dump(mode="json")
            encoded = json.dumps(
                result_payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            ).encode("utf-8")
        except (TypeError, ValueError):
            error = ToolError(
                code=ToolErrorCode.INTERNAL_ERROR,
                message="tool result could not be serialized",
            )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                started=started,
                timeout_ms=effective_timeout_ms,
            )
        if len(encoded) > contract.limits.max_output_bytes:
            error = ToolError(
                code=ToolErrorCode.OUTPUT_LIMIT_EXCEEDED,
                message=(
                    f"tool output of {len(encoded)} bytes exceeds limit "
                    f"{contract.limits.max_output_bytes} bytes"
                ),
            )
            return self._finish_parsed(
                parsed,
                contract=contract,
                resolved_version=contract.version,
                status=ToolStatus.FAILED,
                error=error,
                output_bytes=len(encoded),
                started=started,
                timeout_ms=effective_timeout_ms,
            )

        return self._finish_parsed(
            parsed,
            contract=contract,
            resolved_version=contract.version,
            status=ToolStatus.SUCCEEDED,
            result_payload=result_payload,
            error=None,
            output_bytes=len(encoded),
            started=started,
            timeout_ms=effective_timeout_ms,
        )

    def _finish_parsed(
        self,
        parsed: ToolCallRequest,
        *,
        contract: ToolContract | None = None,
        resolved_version: str | None = None,
        status: ToolStatus,
        result_payload: dict[str, Any] | None = None,
        error: ToolError | None,
        output_bytes: int = 0,
        started: float,
        timeout_ms: int | None = None,
    ) -> ToolResult:
        return self._finish(
            call_id=parsed.call_id,
            tool_name=parsed.tool_name,
            requested_version=parsed.tool_version,
            resolved_version=resolved_version,
            contract=contract,
            arguments=parsed.arguments,
            status=status,
            result_payload=result_payload,
            error=error,
            output_bytes=output_bytes,
            started=started,
            timeout_ms=timeout_ms,
            task_id=parsed.task_id,
            correlation_id=parsed.correlation_id,
            causation_id=parsed.causation_id,
            session_id=parsed.session_id,
            operation_id=parsed.operation_id,
            idempotency_key=parsed.idempotency_key,
        )

    def _finish(
        self,
        *,
        call_id: str,
        tool_name: str,
        requested_version: str | None,
        resolved_version: str | None,
        contract: ToolContract | None,
        arguments: dict[str, Any],
        status: ToolStatus,
        result_payload: dict[str, Any] | None,
        error: ToolError | None,
        output_bytes: int,
        started: float,
        timeout_ms: int | None,
        task_id: str | None,
        correlation_id: str | None,
        causation_id: str | None,
        session_id: str | None,
        operation_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> ToolResult:
        duration_ms = max(0, int(round((time.monotonic() - started) * 1000)))
        payload: dict[str, Any] = {
            "call_id": call_id,
            "tool_name": tool_name,
            "tool_version": resolved_version or requested_version,
            "operation_id": operation_id,
            "idempotency_key": idempotency_key,
            "requested_tool_version": requested_version,
            "status": status.value,
            "arguments": _safe_audit_arguments(arguments),
            "result_keys": sorted(result_payload) if result_payload is not None else [],
            "risk": contract.risk.value if contract is not None else None,
            "permissions": (
                sorted(permission.value for permission in contract.permissions)
                if contract is not None
                else []
            ),
            "requires_approval": contract.requires_approval if contract is not None else False,
            "timeout_ms": timeout_ms,
            "duration_ms": duration_ms,
            "output_bytes": output_bytes,
            "error": error.model_dump(mode="json") if error is not None else None,
        }
        event = self.events.append_event(
            event_type=AUDIT_EVENT_TYPE,
            task_id=task_id,
            session_id=session_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
            provenance="tool_registry",
            payload=payload,
        )
        return ToolResult(
            call_id=call_id,
            tool_name=tool_name,
            tool_version=resolved_version or requested_version,
            status=status,
            result=result_payload,
            error=error,
            duration_ms=duration_ms,
            output_bytes=output_bytes,
            audit_event_id=event.event_id,
        )


def _format_validation_error(exc: ValidationError) -> str:
    errors = exc.errors(include_url=False, include_input=False)
    pieces: list[str] = []
    for item in errors[:5]:
        location = ".".join(str(part) for part in item.get("loc", ()))
        message = str(item.get("msg", "invalid value"))
        pieces.append(f"{location}: {message}" if location else message)
    if len(errors) > 5:
        pieces.append(f"... and {len(errors) - 5} more")
    return ("; ".join(pieces) or "invalid request")[:1_500]


def _extract_str(raw: Mapping[str, Any] | None, key: str) -> str | None:
    if not isinstance(raw, Mapping):
        return None
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        return None
    return value[:200]


def _safe_audit_arguments(arguments: Mapping[str, Any]) -> dict[str, Any]:
    try:
        redacted = redact_sensitive(dict(arguments))
        normalized = json.loads(
            json.dumps(redacted, ensure_ascii=False, sort_keys=True, default=str)
        )
    except (TypeError, ValueError, RecursionError):
        return {"_unserializable": True}
    return normalized if isinstance(normalized, dict) else {"_invalid": True}
