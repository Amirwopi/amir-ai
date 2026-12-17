"""Deterministic rule evaluators over workspace files, structured data, and outputs."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .budget import BudgetTracker
from .errors import PathBoundaryError
from .models import (
    DirectoryStructureRule,
    ExpectedOutputRule,
    FileContentRule,
    FileExistsRule,
    FileHashRule,
    ProcessExitCodeRule,
    ProcessRequest,
    StructuredDataRule,
    VerificationEvidence,
    VerificationRule,
    VerificationStatus,
)
from .process import ProcessRunner

_READ_CHUNK_SIZE = 64 * 1024
_EXCERPT_LIMIT = 240


@dataclass(frozen=True)
class EvaluationContext:
    workspace_root: Path
    tracker: BudgetTracker
    runner: ProcessRunner | None
    inputs: dict[str, Any]


@dataclass(frozen=True)
class RuleOutcome:
    status: VerificationStatus
    summary: str
    evidence: list[VerificationEvidence]


def evaluate_rule(rule: VerificationRule, context: EvaluationContext) -> RuleOutcome:
    """Dispatch a validated rule to its deterministic evaluator."""

    if isinstance(rule, FileExistsRule):
        return _eval_file_exists(rule, context)
    if isinstance(rule, FileContentRule):
        return _eval_file_content(rule, context)
    if isinstance(rule, FileHashRule):
        return _eval_file_hash(rule, context)
    if isinstance(rule, DirectoryStructureRule):
        return _eval_directory_structure(rule, context)
    if isinstance(rule, ProcessExitCodeRule):
        return _eval_process_exit_code(rule, context)
    if isinstance(rule, StructuredDataRule):
        return _eval_structured_data(rule, context)
    if isinstance(rule, ExpectedOutputRule):
        return _eval_expected_output(rule, context)
    raise TypeError(f"unsupported verification rule: {type(rule).__name__}")


def _evidence(
    kind: str,
    source: str,
    summary: str,
    data: dict[str, Any] | None = None,
) -> VerificationEvidence:
    return VerificationEvidence(
        kind=kind,
        source=source or ".",
        summary=summary,
        data=data or {},
    )


def _truncate(value: str, limit: int = _EXCERPT_LIMIT) -> str:
    if len(value) <= limit:
        return value
    return f"{value[:limit]}...[truncated {len(value) - limit} chars]"


def _resolve_path(context: EvaluationContext, relative: str, *, base: Path | None = None) -> Path:
    anchor = base if base is not None else context.workspace_root
    candidate = (anchor / relative).resolve()
    if not candidate.is_relative_to(context.workspace_root):
        raise PathBoundaryError(f"resolved path escapes workspace root: {relative}")
    return candidate


def _read_bytes(path: Path, tracker: BudgetTracker) -> bytes:
    tracker.ensure_bytes(path.stat().st_size)
    chunks: list[bytes] = []
    with path.open("rb") as stream:
        while True:
            tracker.check_time()
            chunk = stream.read(_READ_CHUNK_SIZE)
            if not chunk:
                break
            tracker.consume_bytes(len(chunk))
            chunks.append(chunk)
    return b"".join(chunks)


def _hash_file(path: Path, algorithm: str, tracker: BudgetTracker) -> str:
    tracker.ensure_bytes(path.stat().st_size)
    digest = hashlib.new(algorithm)
    with path.open("rb") as stream:
        while True:
            tracker.check_time()
            chunk = stream.read(_READ_CHUNK_SIZE)
            if not chunk:
                break
            tracker.consume_bytes(len(chunk))
            digest.update(chunk)
    return digest.hexdigest()


def _eval_file_exists(rule: FileExistsRule, context: EvaluationContext) -> RuleOutcome:
    target = _resolve_path(context, rule.path)
    exists = target.exists()
    is_file = target.is_file()
    is_dir = target.is_dir()
    matched = is_file == rule.expected
    evidence = _evidence(
        "file_exists",
        rule.path,
        "regular file existence matched expectation"
        if matched
        else "regular file existence did not match expectation",
        {
            "path": rule.path,
            "expected": rule.expected,
            "exists": exists,
            "is_file": is_file,
            "is_directory": is_dir,
        },
    )
    status = VerificationStatus.PASS if matched else VerificationStatus.FAIL
    return RuleOutcome(
        status,
        f"expected file existence {rule.expected} at {rule.path}",
        [evidence],
    )


def _eval_file_content(rule: FileContentRule, context: EvaluationContext) -> RuleOutcome:
    target = _resolve_path(context, rule.path)
    if not target.is_file():
        evidence = _evidence(
            "file_content",
            rule.path,
            "target is not a regular file",
            {"path": rule.path, "match": rule.match, "exists": target.exists()},
        )
        return RuleOutcome(VerificationStatus.FAIL, f"file not found: {rule.path}", [evidence])

    raw = _read_bytes(target, context.tracker)
    try:
        actual = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        evidence = _evidence(
            "file_content",
            rule.path,
            "target is not valid UTF-8",
            {"path": rule.path, "match": rule.match, "decode_error": str(exc)},
        )
        return RuleOutcome(
            VerificationStatus.FAIL, f"file is not valid UTF-8: {rule.path}", [evidence]
        )

    matched = _content_matches(actual, rule)
    evidence = _evidence(
        "file_content",
        rule.path,
        "file content matched expectation" if matched else "file content did not match expectation",
        {
            "path": rule.path,
            "match": rule.match,
            "case_sensitive": rule.case_sensitive,
            "expected_matches": matched,
            "actual_length": len(actual),
            "expected_excerpt": _truncate(rule.expected),
            "actual_excerpt": _truncate(actual),
        },
    )
    status = VerificationStatus.PASS if matched else VerificationStatus.FAIL
    return RuleOutcome(status, f"file content {rule.match} check at {rule.path}", [evidence])


def _content_matches(actual: str, rule: FileContentRule) -> bool:
    if rule.match == "regex":
        flags = 0 if rule.case_sensitive else re.IGNORECASE
        return re.search(rule.expected, actual, flags) is not None
    haystack = actual if rule.case_sensitive else actual.casefold()
    needle = rule.expected if rule.case_sensitive else rule.expected.casefold()
    if rule.match == "exact":
        return haystack == needle
    return needle in haystack


def _eval_file_hash(rule: FileHashRule, context: EvaluationContext) -> RuleOutcome:
    target = _resolve_path(context, rule.path)
    if not target.is_file():
        evidence = _evidence(
            "file_hash",
            rule.path,
            "target is not a regular file",
            {"path": rule.path, "algorithm": rule.algorithm, "exists": target.exists()},
        )
        return RuleOutcome(VerificationStatus.FAIL, f"file not found: {rule.path}", [evidence])

    actual = _hash_file(target, rule.algorithm, context.tracker)
    matched = actual == rule.expected_digest
    evidence = _evidence(
        "file_hash",
        rule.path,
        "file digest matched" if matched else "file digest differed",
        {
            "path": rule.path,
            "algorithm": rule.algorithm,
            "expected_digest": rule.expected_digest,
            "actual_digest": actual,
        },
    )
    status = VerificationStatus.PASS if matched else VerificationStatus.FAIL
    return RuleOutcome(status, f"{rule.algorithm} digest check at {rule.path}", [evidence])


def _eval_directory_structure(
    rule: DirectoryStructureRule, context: EvaluationContext
) -> RuleOutcome:
    root = _resolve_path(context, rule.root)
    if not root.is_dir():
        evidence = _evidence(
            "directory_structure",
            rule.root,
            "structure root is missing or not a directory",
            {"root": rule.root, "exists": root.exists(), "is_directory": root.is_dir()},
        )
        return RuleOutcome(VerificationStatus.FAIL, f"directory missing: {rule.root}", [evidence])

    missing_files: list[str] = []
    wrong_type_files: list[str] = []
    for relative in rule.required_files:
        target = _resolve_path(context, relative, base=root)
        if not target.exists():
            missing_files.append(relative)
        elif not target.is_file():
            wrong_type_files.append(relative)

    missing_directories: list[str] = []
    wrong_type_directories: list[str] = []
    for relative in rule.required_directories:
        target = _resolve_path(context, relative, base=root)
        if not target.exists():
            missing_directories.append(relative)
        elif not target.is_dir():
            wrong_type_directories.append(relative)

    forbidden_present: list[str] = []
    for relative in rule.forbidden_paths:
        target = _resolve_path(context, relative, base=root)
        if os.path.lexists(target):
            forbidden_present.append(relative)

    unexpected_top_level: list[str] = []
    if rule.exact_top_level:
        expected_top: set[str] = set()
        for relative in (*rule.required_files, *rule.required_directories):
            parts = [part for part in relative.split("/") if part not in ("", ".")]
            if parts:
                expected_top.add(parts[0])
        actual_top = {entry.name for entry in root.iterdir()}
        unexpected_top_level = sorted(actual_top - expected_top)

    problems = (
        missing_files
        or wrong_type_files
        or missing_directories
        or wrong_type_directories
        or forbidden_present
        or unexpected_top_level
    )
    evidence = _evidence(
        "directory_structure",
        rule.root,
        "directory structure matched" if not problems else "directory structure mismatch",
        {
            "root": rule.root,
            "missing_files": missing_files,
            "wrong_type_files": wrong_type_files,
            "missing_directories": missing_directories,
            "wrong_type_directories": wrong_type_directories,
            "forbidden_present": forbidden_present,
            "unexpected_top_level": unexpected_top_level,
        },
    )
    if problems:
        return RuleOutcome(
            VerificationStatus.FAIL,
            f"directory structure check failed at {rule.root}",
            [evidence],
        )
    return RuleOutcome(
        VerificationStatus.PASS,
        f"directory structure check passed at {rule.root}",
        [evidence],
    )


def _eval_process_exit_code(rule: ProcessExitCodeRule, context: EvaluationContext) -> RuleOutcome:
    cwd = _resolve_path(context, rule.cwd)
    if context.runner is None:
        evidence = _evidence(
            "process_runner",
            rule.rule_id,
            "no process runner was injected; refusing to execute command",
            {
                "reason": "no_runner_configured",
                "command": list(rule.command),
                "expected_exit_codes": list(rule.expected_exit_codes),
            },
        )
        return RuleOutcome(
            VerificationStatus.INCONCLUSIVE,
            "process exit code cannot be checked without an injected runner",
            [evidence],
        )
    if not cwd.is_dir():
        evidence = _evidence(
            "process_result",
            rule.rule_id,
            "working directory is missing or not a directory",
            {"cwd": rule.cwd, "exists": cwd.exists(), "is_directory": cwd.is_dir()},
        )
        return RuleOutcome(VerificationStatus.FAIL, f"process cwd missing: {rule.cwd}", [evidence])

    remaining = context.tracker.check_time()
    effective_timeout = min(rule.timeout_seconds or remaining, remaining)
    request = ProcessRequest(
        command=list(rule.command),
        cwd=str(cwd),
        timeout_seconds=effective_timeout,
    )
    started = time.monotonic()
    result = context.runner.run(request)
    # A runner that ignores its timeout must not produce a conclusive result.
    context.tracker.check_time()
    elapsed = time.monotonic() - started
    exceeded_rule_timeout = (
        rule.timeout_seconds is not None and not result.timed_out and elapsed > rule.timeout_seconds
    )

    if result.timed_out or exceeded_rule_timeout:
        timeout_source = "runner" if result.timed_out else "elapsed"
        evidence = _evidence(
            "process_result",
            rule.rule_id,
            "process timed out",
            {
                "command": list(rule.command),
                "cwd": rule.cwd,
                "timeout_seconds": effective_timeout,
                "timed_out": True,
                "timeout_source": timeout_source,
                "exit_code": result.exit_code,
                "stdout_excerpt": _truncate(result.stdout),
                "stderr_excerpt": _truncate(result.stderr),
            },
        )
        return RuleOutcome(
            VerificationStatus.INCONCLUSIVE,
            f"process timed out after {effective_timeout:.3f}s",
            [evidence],
        )

    matched = result.exit_code in rule.expected_exit_codes
    evidence = _evidence(
        "process_result",
        rule.rule_id,
        "process exit code matched" if matched else "process exit code differed",
        {
            "command": list(rule.command),
            "cwd": rule.cwd,
            "timeout_seconds": effective_timeout,
            "timed_out": False,
            "exit_code": result.exit_code,
            "expected_exit_codes": list(rule.expected_exit_codes),
            "duration_ms": result.duration_ms,
            "stdout_excerpt": _truncate(result.stdout),
            "stderr_excerpt": _truncate(result.stderr),
        },
    )
    status = VerificationStatus.PASS if matched else VerificationStatus.FAIL
    return RuleOutcome(status, f"process exit code {result.exit_code}", [evidence])


def _json_type_matches(value: Any, expected_type: str) -> bool:
    if expected_type == "null":
        return value is None
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return False


def _decode_pointer(pointer: str) -> list[str]:
    if pointer == "":
        return []
    return [token.replace("~1", "/").replace("~0", "~") for token in pointer.split("/")[1:]]


def _resolve_pointer(document: Any, pointer: str) -> tuple[bool, Any]:
    current = document
    for token in _decode_pointer(pointer):
        if isinstance(current, dict):
            if token not in current:
                return False, None
            current = current[token]
        elif isinstance(current, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", token):
                return False, None
            index = int(token)
            if index >= len(current):
                return False, None
            current = current[index]
        else:
            return False, None
    return True, current


def _json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _json_equal(left[key], right[key]) for key in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _json_equal(left_item, right_item)
            for left_item, right_item in zip(left, right, strict=True)
        )
    return left == right


def _parse_structured(path: Path, format_name: str, tracker: BudgetTracker) -> Any:
    text = _read_bytes(path, tracker).decode("utf-8")
    if format_name == "json":
        return json.loads(text)
    return tomllib.loads(text)


def _eval_structured_data(rule: StructuredDataRule, context: EvaluationContext) -> RuleOutcome:
    target = _resolve_path(context, rule.path)
    if not target.is_file():
        evidence = _evidence(
            "structured_data",
            rule.path,
            "target is not a regular file",
            {"path": rule.path, "format": rule.format, "exists": target.exists()},
        )
        return RuleOutcome(VerificationStatus.FAIL, f"file not found: {rule.path}", [evidence])

    try:
        document = _parse_structured(target, rule.format, context.tracker)
    except UnicodeDecodeError as exc:
        evidence = _evidence(
            "structured_data",
            rule.path,
            "structured data is not valid UTF-8",
            {"path": rule.path, "format": rule.format, "error": str(exc)},
        )
        return RuleOutcome(
            VerificationStatus.FAIL,
            f"structured data is not valid UTF-8: {rule.path}",
            [evidence],
        )
    except (json.JSONDecodeError, tomllib.TOMLDecodeError) as exc:
        evidence = _evidence(
            "structured_data",
            rule.path,
            "structured data failed to parse",
            {"path": rule.path, "format": rule.format, "parse_error": str(exc)},
        )
        return RuleOutcome(
            VerificationStatus.FAIL,
            f"structured data failed to parse: {rule.path}",
            [evidence],
        )

    failures: list[dict[str, Any]] = []
    if rule.root_type is not None and not _json_type_matches(document, rule.root_type):
        failures.append(
            {
                "reason": "root_type_mismatch",
                "expected": rule.root_type,
                "actual_type": _observed_type_name(document),
            }
        )
    for pointer in rule.required_pointers:
        found, _ = _resolve_pointer(document, pointer)
        if not found:
            failures.append({"reason": "missing_pointer", "pointer": pointer})
    for pointer, expected in rule.expected_values.items():
        found, actual = _resolve_pointer(document, pointer)
        if not found:
            failures.append({"reason": "missing_pointer", "pointer": pointer})
        elif not _json_equal(actual, expected):
            failures.append(
                {
                    "reason": "value_mismatch",
                    "pointer": pointer,
                    "expected": expected,
                    "actual": actual,
                }
            )

    matched = not failures
    evidence = _evidence(
        "structured_data",
        rule.path,
        "structured data matched expectations" if matched else "structured data validation failed",
        {
            "path": rule.path,
            "format": rule.format,
            "root_type": rule.root_type,
            "required_pointers": list(rule.required_pointers),
            "checked_values": len(rule.expected_values),
            "failures": failures,
        },
    )
    status = VerificationStatus.PASS if matched else VerificationStatus.FAIL
    return RuleOutcome(
        status,
        f"{rule.format} validation at {rule.path}",
        [evidence],
    )


def _observed_type_name(value: Any) -> str:
    for type_name in ("null", "boolean", "integer", "number", "string", "array", "object"):
        if _json_type_matches(value, type_name):
            return type_name
    return type(value).__name__


def _eval_expected_output(rule: ExpectedOutputRule, context: EvaluationContext) -> RuleOutcome:
    if rule.source_key not in context.inputs:
        evidence = _evidence(
            "expected_output",
            f"input:{rule.source_key}",
            "expected output key was not supplied",
            {"source_key": rule.source_key, "comparison": rule.comparison},
        )
        return RuleOutcome(
            VerificationStatus.INCONCLUSIVE,
            f"missing output input: {rule.source_key}",
            [evidence],
        )

    actual = context.inputs[rule.source_key]
    if rule.comparison in ("exact", "contains"):
        if not isinstance(actual, str):
            evidence = _evidence(
                "expected_output",
                f"input:{rule.source_key}",
                "actual output must be a string for this comparison",
                {
                    "source_key": rule.source_key,
                    "comparison": rule.comparison,
                    "actual_type": type(actual).__name__,
                },
            )
            return RuleOutcome(
                VerificationStatus.ERROR,
                f"invalid input type for {rule.source_key}",
                [evidence],
            )
        if rule.comparison == "exact":
            matched = actual == rule.expected
        else:
            matched = rule.expected in actual
        evidence = _evidence(
            "expected_output",
            f"input:{rule.source_key}",
            "output matched expectation" if matched else "output did not match expectation",
            {
                "source_key": rule.source_key,
                "comparison": rule.comparison,
                "matched": matched,
                "expected_excerpt": _truncate(rule.expected),
                "actual_excerpt": _truncate(actual),
            },
        )
        status = VerificationStatus.PASS if matched else VerificationStatus.FAIL
        return RuleOutcome(status, f"expected output {rule.comparison} check", [evidence])

    parsed_actual: Any
    if isinstance(actual, str):
        try:
            parsed_actual = json.loads(actual)
        except json.JSONDecodeError as exc:
            evidence = _evidence(
                "expected_output",
                f"input:{rule.source_key}",
                "actual output is not valid JSON",
                {
                    "source_key": rule.source_key,
                    "comparison": rule.comparison,
                    "parse_error": str(exc),
                },
            )
            return RuleOutcome(
                VerificationStatus.FAIL,
                f"actual output is not valid JSON: {rule.source_key}",
                [evidence],
            )
    else:
        parsed_actual = actual
    matched = _json_equal(parsed_actual, rule.expected)
    evidence = _evidence(
        "expected_output",
        f"input:{rule.source_key}",
        "JSON output matched expectation" if matched else "JSON output did not match expectation",
        {
            "source_key": rule.source_key,
            "comparison": rule.comparison,
            "matched": matched,
            "expected": rule.expected,
            "actual": parsed_actual,
        },
    )
    status = VerificationStatus.PASS if matched else VerificationStatus.FAIL
    return RuleOutcome(status, "expected JSON output check", [evidence])
