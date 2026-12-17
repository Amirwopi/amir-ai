from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from app.persistence import EventStore
from app.tools import (
    AUDIT_EVENT_TYPE,
    FilesystemPolicy,
    FilesystemPolicyError,
    ToolCallRequest,
    ToolContract,
    ToolContractPolicyError,
    ToolErrorCode,
    ToolExecutionError,
    ToolLimits,
    ToolNotFoundError,
    ToolPermission,
    ToolRegistrationError,
    ToolRegistry,
    ToolResult,
    ToolRisk,
    ToolStatus,
    build_readonly_registry,
)


def _call(
    registry: ToolRegistry,
    tool_name: str,
    *,
    arguments: dict[str, Any] | None = None,
    **metadata: Any,
) -> ToolResult:
    return registry.invoke(
        ToolCallRequest(
            tool_name=tool_name,
            arguments=arguments or {},
            **metadata,
        )
    )


def _events(events: EventStore) -> list[Any]:
    return events.list_records()


def _read_model() -> tuple[type[BaseModel], type[BaseModel]]:
    class Args(BaseModel):
        model_config = ConfigDict(extra="forbid")

        token: str
        value: str = "ok"

    class Result(BaseModel):
        model_config = ConfigDict(extra="forbid")

        value: str

    return Args, Result


def test_registry_discovers_builtin_read_only_tools(tmp_path: Path):
    registry = build_readonly_registry(EventStore(tmp_path / "events.jsonl"), [tmp_path])
    descriptors = registry.list_tools()

    assert [descriptor.name for descriptor in descriptors] == [
        "filesystem.file_metadata",
        "filesystem.list_directory",
        "filesystem.read_text_file",
    ]
    for descriptor in descriptors:
        assert descriptor.version == "1.0.0"
        assert descriptor.risk is ToolRisk.READ_ONLY
        assert descriptor.permissions == (ToolPermission.FILESYSTEM_READ,)
        assert descriptor.requires_approval is False
        assert descriptor.limits.timeout_ms > 0
        assert descriptor.limits.max_output_bytes > 0
        assert descriptor.args_schema.get("additionalProperties") is False
    assert registry.describe("filesystem.read_text_file").version == "1.0.0"
    with pytest.raises(ToolNotFoundError):
        registry.describe("shell.exec")


def test_list_directory_is_sorted_bounded_and_audited(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "alpha.txt").write_text("hello", encoding="utf-8")
    (root / "subdir").mkdir()
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [root])

    result = _call(
        registry,
        "filesystem.list_directory",
        arguments={"path": ".", "max_entries": 10},
        call_id="call-list-1",
        task_id="task-1",
        correlation_id="corr-1",
    )

    assert result.status is ToolStatus.SUCCEEDED
    assert result.result is not None
    assert [entry["name"] for entry in result.result["entries"]] == ["alpha.txt", "subdir"]
    assert [entry["kind"] for entry in result.result["entries"]] == ["file", "directory"]
    assert result.result["entries"][0]["size_bytes"] == 5
    assert result.result["truncated"] is False

    records = _events(events)
    assert len(records) == 1
    event = records[0]
    assert event.event_type == AUDIT_EVENT_TYPE
    assert event.provenance == "tool_registry"
    assert event.task_id == "task-1"
    assert event.correlation_id == "corr-1"
    assert event.payload["call_id"] == "call-list-1"
    assert event.payload["tool_name"] == "filesystem.list_directory"
    assert event.payload["status"] == "succeeded"
    assert event.payload["arguments"] == {"path": ".", "max_entries": 10}
    assert result.audit_event_id == event.event_id

    reopened = EventStore(tmp_path / "events.jsonl").list_records()
    assert len(reopened) == 1
    assert reopened[0].event_id == event.event_id


def test_list_directory_truncates_at_max_entries(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    for name in ["a.txt", "b.txt", "c.txt", "d.txt", "e.txt"]:
        (root / name).write_text(name, encoding="utf-8")
    registry = build_readonly_registry(EventStore(tmp_path / "events.jsonl"), [root])

    result = _call(
        registry,
        "filesystem.list_directory",
        arguments={"path": ".", "max_entries": 2},
    )

    assert result.succeeded
    assert result.result is not None
    assert len(result.result["entries"]) == 2
    assert result.result["truncated"] is True
    assert [entry["name"] for entry in result.result["entries"]] == sorted(
        entry["name"] for entry in result.result["entries"]
    )


def test_file_metadata_returns_typed_metadata(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    file_path = root / "note.txt"
    file_path.write_bytes(b"hello world")
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [root])

    result = _call(registry, "filesystem.file_metadata", arguments={"path": "note.txt"})
    directory_result = _call(registry, "filesystem.file_metadata", arguments={"path": str(root)})

    assert result.succeeded
    assert result.result is not None
    assert result.result["name"] == "note.txt"
    assert result.result["kind"] == "file"
    assert result.result["size_bytes"] == 11
    assert result.result["modified_at"]
    assert Path(result.result["path"]) == file_path.resolve()
    assert directory_result.succeeded
    assert directory_result.result is not None
    assert directory_result.result["kind"] == "directory"
    assert len(_events(events)) == 2


def test_read_text_file_bounds_offset_and_multibyte_boundary(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "ascii.txt").write_text("abcdef", encoding="utf-8")
    (root / "utf8.txt").write_text("ééé", encoding="utf-8")
    registry = build_readonly_registry(EventStore(tmp_path / "events.jsonl"), [root])

    first = _call(
        registry,
        "filesystem.read_text_file",
        arguments={"path": "ascii.txt", "max_bytes": 3},
    )
    second = _call(
        registry,
        "filesystem.read_text_file",
        arguments={"path": "ascii.txt", "offset_bytes": 3, "max_bytes": 10},
    )
    multibyte_first = _call(
        registry,
        "filesystem.read_text_file",
        arguments={"path": "utf8.txt", "max_bytes": 3},
    )
    multibyte_second = _call(
        registry,
        "filesystem.read_text_file",
        arguments={"path": "utf8.txt", "offset_bytes": 2, "max_bytes": 10},
    )

    assert first.result == {
        "path": str((root / "ascii.txt").resolve()),
        "content": "abc",
        "encoding": "utf-8",
        "offset_bytes": 0,
        "bytes_read": 3,
        "next_offset_bytes": 3,
        "total_size_bytes": 6,
        "truncated": True,
    }
    assert second.result["content"] == "def"
    assert second.result["bytes_read"] == 3
    assert second.result["next_offset_bytes"] == 6
    assert second.result["truncated"] is False
    assert multibyte_first.result["content"] == "é"
    assert multibyte_first.result["bytes_read"] == 2
    assert multibyte_first.result["next_offset_bytes"] == 2
    assert multibyte_first.result["truncated"] is True
    assert multibyte_second.result["content"] == "éé"
    assert multibyte_second.result["bytes_read"] == 4
    assert multibyte_second.result["truncated"] is False


def test_read_text_file_rejects_invalid_utf8_directory_missing_and_bad_limits(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "binary.bin").write_bytes(b"\xff\xfe")
    (root / "sub").mkdir()
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [root])

    invalid_encoding = _call(
        registry, "filesystem.read_text_file", arguments={"path": "binary.bin"}
    )
    directory = _call(registry, "filesystem.read_text_file", arguments={"path": "sub"})
    missing = _call(registry, "filesystem.read_text_file", arguments={"path": "missing.txt"})
    bad_limit = _call(
        registry,
        "filesystem.read_text_file",
        arguments={"path": "binary.bin", "max_bytes": 0},
    )

    assert invalid_encoding.error is not None
    assert invalid_encoding.error.code is ToolErrorCode.INVALID_ENCODING
    assert directory.error is not None
    assert directory.error.code is ToolErrorCode.NOT_A_FILE
    assert missing.error is not None
    assert missing.error.code is ToolErrorCode.NOT_FOUND
    assert bad_limit.error is not None
    assert bad_limit.error.code is ToolErrorCode.INVALID_ARGUMENTS
    records = _events(events)
    assert len(records) == 4
    assert [record.payload["status"] for record in records] == ["failed"] * 4


def test_path_traversal_and_outside_absolute_paths_are_rejected_and_audited(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "ok.txt").write_text("inside", encoding="utf-8")
    secret = tmp_path / "secret.txt"
    secret.write_text("top secret", encoding="utf-8")
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [root])

    traversal = _call(registry, "filesystem.read_text_file", arguments={"path": "../secret.txt"})
    absolute_outside = _call(registry, "filesystem.read_text_file", arguments={"path": str(secret)})
    absolute_inside = _call(
        registry, "filesystem.read_text_file", arguments={"path": str(root / "ok.txt")}
    )
    nul_path = registry.invoke(
        {
            "tool_name": "filesystem.read_text_file",
            "arguments": {"path": "bad\x00name"},
        }
    )

    assert traversal.error is not None
    assert traversal.error.code is ToolErrorCode.PATH_TRAVERSAL
    assert traversal.result is None
    assert absolute_outside.error is not None
    assert absolute_outside.error.code is ToolErrorCode.PATH_NOT_ALLOWED
    assert absolute_inside.succeeded
    assert absolute_inside.result is not None
    assert absolute_inside.result["content"] == "inside"
    assert nul_path.error is not None
    assert nul_path.error.code is ToolErrorCode.INVALID_ARGUMENTS

    records = _events(events)
    assert len(records) == 4
    assert all(record.event_type == AUDIT_EVENT_TYPE for record in records)
    assert records[0].payload["status"] == "failed"
    assert records[0].payload["error"]["code"] == "path_traversal"
    assert records[1].payload["error"]["code"] == "path_not_allowed"
    serialized = json.dumps([record.payload for record in records], ensure_ascii=False)
    assert "top secret" not in serialized


def test_symlink_escape_is_rejected_when_symlinks_are_available(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside secret", encoding="utf-8")
    inside = root / "inside.txt"
    inside.write_text("inside", encoding="utf-8")
    link_file = root / "escape.txt"
    link_dir = root / "escape_dir"
    try:
        os.symlink(outside, link_file)
        os.symlink(tmp_path, link_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is not permitted in this environment")

    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [root])

    read_escape = _call(registry, "filesystem.read_text_file", arguments={"path": "escape.txt"})
    metadata_escape = _call(registry, "filesystem.file_metadata", arguments={"path": "escape.txt"})
    list_escape = _call(registry, "filesystem.list_directory", arguments={"path": "escape_dir"})

    for result in (read_escape, metadata_escape, list_escape):
        assert result.status is ToolStatus.FAILED
        assert result.error is not None
        assert result.error.code is ToolErrorCode.SYMLINK_ESCAPE
    records = _events(events)
    assert len(records) == 3
    assert all(record.payload["error"]["code"] == "symlink_escape" for record in records)
    assert "outside secret" not in json.dumps([record.payload for record in records])


def test_unknown_version_mismatch_malformed_and_invalid_arguments_are_all_audited(
    tmp_path: Path,
):
    root = tmp_path / "root"
    root.mkdir()
    (root / "file.txt").write_text("x", encoding="utf-8")
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [root])

    calls = [
        registry.invoke({"tool_name": "does.not_exist", "arguments": {}}),
        registry.invoke(
            {
                "tool_name": "filesystem.file_metadata",
                "tool_version": "9.9.9",
                "arguments": {"path": "file.txt"},
            }
        ),
        registry.invoke({"arguments": {"path": "file.txt"}}),
        registry.invoke(
            {
                "tool_name": "filesystem.file_metadata",
                "arguments": {"path": "file.txt"},
                "unexpected": True,
            }
        ),
        _call(
            registry,
            "filesystem.file_metadata",
            arguments={"path": "file.txt", "extra": "nope"},
        ),
        _call(
            registry,
            "filesystem.file_metadata",
            arguments={"path": "file.txt"},
            timeout_ms=99_999,
        ),
        registry.invoke({"tool_name": "filesystem.file_metadata", "arguments": "nope"}),
        registry.invoke("not-a-request"),
    ]

    expected_codes = [
        ToolErrorCode.TOOL_NOT_FOUND,
        ToolErrorCode.TOOL_VERSION_MISMATCH,
        ToolErrorCode.INVALID_REQUEST,
        ToolErrorCode.INVALID_REQUEST,
        ToolErrorCode.INVALID_ARGUMENTS,
        ToolErrorCode.INVALID_REQUEST,
        ToolErrorCode.INVALID_REQUEST,
        ToolErrorCode.INVALID_REQUEST,
    ]
    for result, expected_code in zip(calls, expected_codes, strict=True):
        assert result.status is ToolStatus.FAILED
        assert result.result is None
        assert result.error is not None
        assert result.error.code is expected_code
        assert result.audit_event_id is not None

    records = _events(events)
    assert len(records) == len(calls)
    assert all(record.event_type == AUDIT_EVENT_TYPE for record in records)
    assert [record.payload["status"] for record in records] == ["failed"] * len(calls)
    assert [record.event_id for record in records] == [result.audit_event_id for result in calls]
    assert records[2].payload["tool_name"] == "unknown"
    assert records[5].payload["timeout_ms"] == 1_000
    assert "99_999" not in json.dumps(records[5].payload)


def test_audit_event_preserves_metadata_redacts_arguments_and_records_contract(
    tmp_path: Path,
):
    events = EventStore(tmp_path / "events.jsonl")
    registry = ToolRegistry(events)
    args_model, result_model = _read_model()

    def handler(arguments: BaseModel, context: Any) -> BaseModel:
        return result_model(value=arguments.value)  # type: ignore[attr-defined]

    registry.register(
        ToolContract(
            name="test.echo",
            version="1.0.0",
            description="Echo a value for contract/audit tests.",
            args_model=args_model,
            result_model=result_model,
            limits=ToolLimits(timeout_ms=1_000, max_output_bytes=1_024),
            risk=ToolRisk.READ_ONLY,
        ),
        handler,
    )

    result = registry.invoke(
        ToolCallRequest(
            tool_name="test.echo",
            tool_version="1.0.0",
            arguments={"token": "super-secret", "value": "payload"},
            call_id="call-42",
            task_id="task-42",
            session_id="session-42",
            correlation_id="corr-42",
            causation_id="cause-42",
        )
    )

    assert result.succeeded
    assert result.result == {"value": "payload"}
    assert result.output_bytes > 0
    event = _events(events)[0]
    assert event.event_type == AUDIT_EVENT_TYPE
    assert event.provenance == "tool_registry"
    assert event.task_id == "task-42"
    assert event.session_id == "session-42"
    assert event.correlation_id == "corr-42"
    assert event.causation_id == "cause-42"
    assert event.payload["call_id"] == "call-42"
    assert event.payload["tool_name"] == "test.echo"
    assert event.payload["tool_version"] == "1.0.0"
    assert event.payload["risk"] == "read_only"
    assert event.payload["arguments"]["token"] == "[REDACTED]"
    assert event.payload["arguments"]["value"] == "payload"
    assert event.payload["result_keys"] == ["value"]
    assert event.payload["timeout_ms"] == 1_000
    assert "super-secret" not in json.dumps(event.model_dump(mode="json"))


def test_successful_idempotency_key_blocks_repeated_execution(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "note.txt").write_text("once", encoding="utf-8")
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [root])
    request = ToolCallRequest(
        tool_name="filesystem.read_text_file",
        arguments={"path": "note.txt"},
        task_id="task-idempotent",
        operation_id="task-idempotent:plan:step:attempt-1",
        idempotency_key="same-logical-operation",
    )

    first = registry.invoke(request)
    second = registry.invoke(request.model_copy(update={"call_id": "second-call"}))

    assert first.succeeded
    assert second.error is not None
    assert second.error.code is ToolErrorCode.IDEMPOTENCY_REPLAY
    assert (
        len([event for event in events.list_records() if event.event_type == AUDIT_EVENT_TYPE]) == 2
    )


def test_output_limit_and_timeout_are_enforced_and_audited(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    registry = ToolRegistry(events)

    class EmptyArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")

    class BlobResult(BaseModel):
        model_config = ConfigDict(extra="forbid")

        data: str

    class SlowResult(BaseModel):
        model_config = ConfigDict(extra="forbid")

        ok: bool = True

    registry.register(
        ToolContract(
            name="test.blob",
            version="1.0.0",
            description="Return output larger than its limit.",
            args_model=EmptyArgs,
            result_model=BlobResult,
            limits=ToolLimits(timeout_ms=1_000, max_output_bytes=32),
            risk=ToolRisk.READ_ONLY,
        ),
        lambda arguments, context: BlobResult(data="x" * 100),
    )

    def slow_handler(arguments: BaseModel, context: Any) -> BaseModel:
        time.sleep(0.25)
        return SlowResult()

    registry.register(
        ToolContract(
            name="test.slow",
            version="1.0.0",
            description="Sleep past its timeout.",
            args_model=EmptyArgs,
            result_model=SlowResult,
            limits=ToolLimits(timeout_ms=30, max_output_bytes=1_024),
            risk=ToolRisk.READ_ONLY,
        ),
        slow_handler,
    )

    blob = _call(registry, "test.blob")
    slow = _call(registry, "test.slow")

    assert blob.status is ToolStatus.FAILED
    assert blob.result is None
    assert blob.error is not None
    assert blob.error.code is ToolErrorCode.OUTPUT_LIMIT_EXCEEDED
    assert blob.output_bytes > 32
    assert slow.status is ToolStatus.FAILED
    assert slow.error is not None
    assert slow.error.code is ToolErrorCode.TIMEOUT
    assert slow.error.retryable is True
    records = _events(events)
    assert len(records) == 2
    assert records[0].payload["error"]["code"] == "output_limit_exceeded"
    assert records[1].payload["error"]["code"] == "timeout"
    assert all(record.payload["status"] == "failed" for record in records)


def test_handler_failures_are_mapped_without_leaking_exception_details(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    registry = ToolRegistry(events)

    class EmptyArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")

    class SimpleResult(BaseModel):
        model_config = ConfigDict(extra="forbid")

        value: str = "ok"

    def undeclared_error(arguments: BaseModel, context: Any) -> BaseModel:
        raise ToolExecutionError(ToolErrorCode.NOT_FOUND, "not here")

    def unexpected_error(arguments: BaseModel, context: Any) -> BaseModel:
        raise RuntimeError("token=very-secret")

    registry.register(
        ToolContract(
            name="test.undeclared",
            version="1.0.0",
            description="Raise an undeclared declared-error code.",
            args_model=EmptyArgs,
            result_model=SimpleResult,
            error_codes=frozenset({ToolErrorCode.IO_ERROR}),
            risk=ToolRisk.READ_ONLY,
        ),
        undeclared_error,
    )
    registry.register(
        ToolContract(
            name="test.unexpected",
            version="1.0.0",
            description="Raise an unexpected exception.",
            args_model=EmptyArgs,
            result_model=SimpleResult,
            risk=ToolRisk.READ_ONLY,
        ),
        unexpected_error,
    )

    undeclared = _call(registry, "test.undeclared")
    unexpected = _call(registry, "test.unexpected")

    assert undeclared.error is not None
    assert undeclared.error.code is ToolErrorCode.INTERNAL_ERROR
    assert unexpected.error is not None
    assert unexpected.error.code is ToolErrorCode.INTERNAL_ERROR
    assert "very-secret" not in unexpected.error.message
    records = _events(events)
    assert len(records) == 2
    assert "very-secret" not in json.dumps([record.model_dump(mode="json") for record in records])


def test_registry_rejects_non_read_only_and_duplicate_registrations(tmp_path: Path):
    registry = ToolRegistry(EventStore(tmp_path / "events.jsonl"))

    class Args(BaseModel):
        model_config = ConfigDict(extra="forbid")

    class Result(BaseModel):
        model_config = ConfigDict(extra="forbid")

    def handler(arguments: BaseModel, context: Any) -> BaseModel:
        return Result()

    with pytest.raises(ValueError):
        ToolContract(
            name="test.process",
            version="1.0.0",
            description="Attempt to declare process execution as read-only.",
            args_model=Args,
            result_model=Result,
            permissions=frozenset({ToolPermission.PROCESS_EXECUTE}),
            risk=ToolRisk.READ_ONLY,
        )
    with pytest.raises(ValueError):
        ToolContract(
            name="test.write",
            version="1.0.0",
            description="Write without approval.",
            args_model=Args,
            result_model=Result,
            permissions=frozenset({ToolPermission.FILESYSTEM_WRITE}),
            risk=ToolRisk.LOCAL_WRITE,
        )

    write_contract = ToolContract(
        name="test.write",
        version="1.0.0",
        description="Write with approval.",
        args_model=Args,
        result_model=Result,
        permissions=frozenset({ToolPermission.FILESYSTEM_WRITE}),
        risk=ToolRisk.LOCAL_WRITE,
        requires_approval=True,
    )
    with pytest.raises(ToolContractPolicyError):
        registry.register(write_contract, handler)

    approval_contract = ToolContract(
        name="test.approval",
        version="1.0.0",
        description="Read-only but approval-gated.",
        args_model=Args,
        result_model=Result,
        risk=ToolRisk.READ_ONLY,
        requires_approval=True,
    )
    with pytest.raises(ToolContractPolicyError):
        registry.register(approval_contract, handler)

    read_contract = ToolContract(
        name="test.safe",
        version="1.0.0",
        description="Safe read-only test tool.",
        args_model=Args,
        result_model=Result,
        risk=ToolRisk.READ_ONLY,
    )
    registry.register(read_contract, handler)
    with pytest.raises(ToolRegistrationError):
        registry.register(read_contract, handler)
    assert len(_events(registry.events)) == 0


def test_filesystem_policy_requires_explicit_existing_directory_roots(tmp_path: Path):
    file_path = tmp_path / "file.txt"
    file_path.write_text("x", encoding="utf-8")

    with pytest.raises(FilesystemPolicyError):
        FilesystemPolicy([])
    with pytest.raises(FilesystemPolicyError):
        FilesystemPolicy([tmp_path / "missing"])
    with pytest.raises(FilesystemPolicyError):
        FilesystemPolicy([file_path])
    with pytest.raises(FilesystemPolicyError):
        FilesystemPolicy(str(tmp_path))  # type: ignore[arg-type]

    policy = FilesystemPolicy([tmp_path])
    assert policy.allowed_roots == (tmp_path.resolve(),)
    with pytest.raises(ToolExecutionError) as caught:
        policy.resolve("../escape")
    assert caught.value.error.code is ToolErrorCode.PATH_TRAVERSAL
