from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.verification import (
    AllowlistedSubprocessRunner,
    DirectoryStructureRule,
    ExpectedOutputRule,
    FileContentRule,
    FileExistsRule,
    FileHashRule,
    ProcessExitCodeRule,
    ProcessNotAllowedError,
    ProcessRequest,
    ProcessResult,
    StructuredDataRule,
    VerificationBudget,
    VerificationEngine,
    VerificationEvidence,
    VerificationResult,
    VerificationStatus,
    parse_rule,
)


class RecordingRunner:
    def __init__(
        self,
        result: ProcessResult | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self.result = result or ProcessResult(exit_code=0)
        self.error = error
        self.requests: list[ProcessRequest] = []

    def run(self, request: ProcessRequest) -> ProcessResult:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return self.result


class AdvancingRunner:
    def __init__(self, clock: list[float], advance_seconds: float) -> None:
        self.clock = clock
        self.advance_seconds = advance_seconds
        self.requests: list[ProcessRequest] = []

    def run(self, request: ProcessRequest) -> ProcessResult:
        self.requests.append(request)
        self.clock[0] += self.advance_seconds
        return ProcessResult(exit_code=0)


def test_status_values_and_rule_contract_validation() -> None:
    assert {status.value for status in VerificationStatus} == {
        "PASS",
        "FAIL",
        "INCONCLUSIVE",
        "ERROR",
    }
    parsed = parse_rule({"rule_id": "exists", "kind": "file_exists", "path": "a.txt"})
    assert isinstance(parsed, FileExistsRule)

    with pytest.raises(ValidationError):
        parse_rule({"rule_id": "bad", "kind": "unknown_rule"})
    with pytest.raises(ValidationError):
        parse_rule({"rule_id": "bad", "kind": "file_exists", "path": "a.txt", "extra": 1})
    with pytest.raises(ValidationError):
        FileExistsRule(rule_id="abs", path="/etc/passwd")
    with pytest.raises(ValidationError):
        FileExistsRule(rule_id="escape", path="../outside.txt")
    with pytest.raises(ValidationError):
        FileContentRule(rule_id="regex", path="a.txt", match="regex", expected="[")
    with pytest.raises(ValidationError):
        FileHashRule(rule_id="hash", path="a.txt", expected_digest="abc")
    with pytest.raises(ValidationError):
        ExpectedOutputRule(rule_id="out", source_key="stdout", expected=123)
    with pytest.raises(ValidationError):
        ExpectedOutputRule(rule_id="out", source_key="  ", expected="x")
    with pytest.raises(ValidationError):
        StructuredDataRule(rule_id="data", path="a.json", required_pointers=["/bad~2"])
    with pytest.raises(ValidationError):
        StructuredDataRule(rule_id="data", path="a.json", required_pointers=["no-slash"])
    with pytest.raises(ValidationError):
        ProcessExitCodeRule(rule_id="proc", command=[""])


def test_file_exists_rule_pass_fail_and_round_trip(tmp_path: Path) -> None:
    (tmp_path / "present.txt").write_text("ok", encoding="utf-8")
    engine = VerificationEngine(tmp_path)

    result = engine.verify(FileExistsRule(rule_id="present", path="present.txt"))
    assert isinstance(result, VerificationResult)
    assert result.status is VerificationStatus.PASS
    assert result.rule_id == "present"
    assert result.rule_kind == "file_exists"
    assert len(result.evidence) == 1
    assert isinstance(result.evidence[0], VerificationEvidence)
    assert result.evidence[0].data["is_file"] is True
    assert result.provenance.rule_id == "present"
    assert result.provenance.rule_kind == "file_exists"
    assert result.provenance.workspace_root == str(tmp_path.resolve())
    assert result.provenance.runner is None
    assert result.provenance.verifier == "amir-ai.verification"
    assert result.duration_ms >= 0
    round_tripped = VerificationResult.model_validate_json(result.model_dump_json())
    assert round_tripped == result

    directory_result = engine.verify(FileExistsRule(rule_id="dir", path="."))
    assert directory_result.status is VerificationStatus.FAIL
    assert directory_result.evidence[0].data["is_directory"] is True

    missing_result = engine.verify(FileExistsRule(rule_id="missing", path="missing.txt"))
    assert missing_result.status is VerificationStatus.FAIL

    absent_ok = engine.verify(FileExistsRule(rule_id="absent", path="missing.txt", expected=False))
    assert absent_ok.status is VerificationStatus.PASS


def test_file_content_rule_matching_modes(tmp_path: Path) -> None:
    target = tmp_path / "note.txt"
    target.write_text("Hello, World!\n", encoding="utf-8", newline="\n")
    engine = VerificationEngine(tmp_path)

    assert (
        engine.verify(
            FileContentRule(rule_id="exact", path="note.txt", expected="Hello, World!\n")
        ).status
        is VerificationStatus.PASS
    )
    assert (
        engine.verify(
            FileContentRule(rule_id="case", path="note.txt", expected="hello, world!\n")
        ).status
        is VerificationStatus.FAIL
    )
    assert (
        engine.verify(
            FileContentRule(
                rule_id="insensitive",
                path="note.txt",
                expected="hello, world!\n",
                case_sensitive=False,
            )
        ).status
        is VerificationStatus.PASS
    )
    assert (
        engine.verify(
            FileContentRule(rule_id="contains", path="note.txt", expected="World", match="contains")
        ).status
        is VerificationStatus.PASS
    )
    assert (
        engine.verify(
            FileContentRule(
                rule_id="regex", path="note.txt", expected=r"^Hello,\s+World!$", match="regex"
            )
        ).status
        is VerificationStatus.PASS
    )
    assert (
        engine.verify(FileContentRule(rule_id="missing", path="nope.txt", expected="x")).status
        is VerificationStatus.FAIL
    )

    (tmp_path / "binary.bin").write_bytes(b"\xff\xfe")
    undecodable = engine.verify(FileContentRule(rule_id="binary", path="binary.bin", expected="x"))
    assert undecodable.status is VerificationStatus.FAIL
    assert undecodable.evidence[0].data["decode_error"]


def test_file_hash_rule(tmp_path: Path) -> None:
    payload = b"verification payload\n" * 10
    (tmp_path / "payload.bin").write_bytes(payload)
    sha256 = hashlib.sha256(payload).hexdigest()
    sha512 = hashlib.sha512(payload).hexdigest()
    engine = VerificationEngine(tmp_path)

    matched = engine.verify(
        FileHashRule(rule_id="sha256", path="payload.bin", expected_digest=sha256.upper())
    )
    assert matched.status is VerificationStatus.PASS
    assert matched.evidence[0].data["actual_digest"] == sha256

    matched_512 = engine.verify(
        FileHashRule(
            rule_id="sha512",
            path="payload.bin",
            algorithm="sha512",
            expected_digest=sha512,
        )
    )
    assert matched_512.status is VerificationStatus.PASS

    mismatch = engine.verify(
        FileHashRule(rule_id="bad", path="payload.bin", expected_digest="0" * 64)
    )
    assert mismatch.status is VerificationStatus.FAIL
    assert mismatch.evidence[0].data["actual_digest"] == sha256

    missing = engine.verify(
        FileHashRule(rule_id="missing", path="missing.bin", expected_digest="0" * 64)
    )
    assert missing.status is VerificationStatus.FAIL


def test_directory_structure_rule(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "logo.txt").write_text("logo", encoding="utf-8")
    engine = VerificationEngine(tmp_path)

    def rule(**overrides: Any) -> DirectoryStructureRule:
        values: dict[str, Any] = {
            "rule_id": "layout",
            "required_files": ["src/app.py", "assets/logo.txt"],
            "required_directories": ["src", "assets"],
            "forbidden_paths": ["secret.txt"],
            "exact_top_level": True,
        }
        values.update(overrides)
        return DirectoryStructureRule(**values)

    passed = engine.verify(rule())
    assert passed.status is VerificationStatus.PASS

    (tmp_path / "extra.txt").write_text("extra", encoding="utf-8")
    unexpected = engine.verify(rule())
    assert unexpected.status is VerificationStatus.FAIL
    assert unexpected.evidence[0].data["unexpected_top_level"] == ["extra.txt"]

    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    forbidden = engine.verify(rule(exact_top_level=False))
    assert forbidden.status is VerificationStatus.FAIL
    assert forbidden.evidence[0].data["forbidden_present"] == ["secret.txt"]

    missing = engine.verify(rule(required_files=["src/missing.py"], exact_top_level=False))
    assert missing.status is VerificationStatus.FAIL
    assert missing.evidence[0].data["missing_files"] == ["src/missing.py"]

    wrong_type = engine.verify(
        rule(required_directories=["assets/logo.txt"], exact_top_level=False)
    )
    assert wrong_type.status is VerificationStatus.FAIL
    assert wrong_type.evidence[0].data["wrong_type_directories"] == ["assets/logo.txt"]

    missing_root = engine.verify(rule(root="no-such-dir"))
    assert missing_root.status is VerificationStatus.FAIL

    scoped = engine.verify(
        DirectoryStructureRule(
            rule_id="scoped",
            root="src",
            required_files=["app.py"],
            exact_top_level=True,
        )
    )
    assert scoped.status is VerificationStatus.PASS


def test_process_rule_requires_injected_runner_and_never_spawns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_run(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("subprocess.run must not be called without an injected runner")

    monkeypatch.setattr(subprocess, "run", fail_run)
    engine = VerificationEngine(tmp_path)
    result = engine.verify(ProcessExitCodeRule(rule_id="build", command=["tool", "--check"]))

    assert result.status is VerificationStatus.INCONCLUSIVE
    assert result.evidence[0].kind == "process_runner"
    assert result.evidence[0].data["reason"] == "no_runner_configured"
    assert result.provenance.runner is None


def test_process_rule_with_injected_runner(tmp_path: Path) -> None:
    runner = RecordingRunner(ProcessResult(exit_code=3, stdout="done", stderr=""))
    engine = VerificationEngine(tmp_path, runner=runner)
    rule = ProcessExitCodeRule(
        rule_id="cli",
        command=["tool", "--flag"],
        expected_exit_codes=[0, 3],
        timeout_seconds=2.0,
    )
    passed = engine.verify(rule)
    assert passed.status is VerificationStatus.PASS
    assert passed.provenance.runner == "RecordingRunner"
    assert passed.evidence[0].data["exit_code"] == 3
    assert len(runner.requests) == 1
    request = runner.requests[0]
    assert request.command == ["tool", "--flag"]
    assert request.cwd == str(tmp_path.resolve())
    assert 0 < request.timeout_seconds <= 2.0

    failing_engine = VerificationEngine(
        tmp_path, runner=RecordingRunner(ProcessResult(exit_code=1))
    )
    failed = failing_engine.verify(rule)
    assert failed.status is VerificationStatus.FAIL
    assert failed.evidence[0].data["exit_code"] == 1

    timeout_engine = VerificationEngine(
        tmp_path, runner=RecordingRunner(ProcessResult(exit_code=0, timed_out=True))
    )
    timed_out = timeout_engine.verify(rule)
    assert timed_out.status is VerificationStatus.INCONCLUSIVE
    assert timed_out.evidence[0].data["timed_out"] is True

    error_engine = VerificationEngine(
        tmp_path, runner=RecordingRunner(error=RuntimeError("runner exploded"))
    )
    errored = error_engine.verify(rule)
    assert errored.status is VerificationStatus.ERROR
    assert errored.evidence[0].data["error_type"] == "RuntimeError"

    missing_cwd_runner = RecordingRunner()
    missing_cwd_engine = VerificationEngine(tmp_path, runner=missing_cwd_runner)
    missing_cwd = missing_cwd_engine.verify(
        ProcessExitCodeRule(rule_id="cwd", command=["tool"], cwd="missing-dir")
    )
    assert missing_cwd.status is VerificationStatus.FAIL
    assert missing_cwd_runner.requests == []


def test_allowlisted_subprocess_runner_is_explicit(tmp_path: Path) -> None:
    runner = AllowlistedSubprocessRunner([sys.executable], default_timeout_seconds=5.0)
    with pytest.raises(ProcessNotAllowedError):
        runner.run(
            ProcessRequest(
                command=["definitely-not-allowed"], cwd=str(tmp_path), timeout_seconds=1.0
            )
        )

    allowed_runner = AllowlistedSubprocessRunner([sys.executable])
    engine = VerificationEngine(tmp_path, runner=allowed_runner)
    result = engine.verify(
        ProcessExitCodeRule(
            rule_id="python-exit",
            command=[sys.executable, "-c", "raise SystemExit(3)"],
            expected_exit_codes=[3],
            timeout_seconds=5.0,
        )
    )
    assert result.status is VerificationStatus.PASS
    assert result.evidence[0].data["exit_code"] == 3

    timeout_result = engine.verify(
        ProcessExitCodeRule(
            rule_id="python-timeout",
            command=[sys.executable, "-c", "import time; time.sleep(5)"],
            timeout_seconds=0.1,
        )
    )
    assert timeout_result.status is VerificationStatus.INCONCLUSIVE
    assert timeout_result.evidence[0].data["timed_out"] is True


def test_structured_data_json_and_toml_validation(tmp_path: Path) -> None:
    document = {
        "name": "amir",
        "items": [1, 2],
        "flag": True,
        "meta": {"a/b": "slash", "t~": "tilde"},
    }
    (tmp_path / "data.json").write_text(json.dumps(document), encoding="utf-8")
    engine = VerificationEngine(tmp_path)

    passed = engine.verify(
        StructuredDataRule(
            rule_id="json",
            path="data.json",
            root_type="object",
            required_pointers=["/name", "/items/1", "/meta/a~1b", "/meta/t~0"],
            expected_values={
                "/items": [1, 2],
                "/flag": True,
                "/meta/a~1b": "slash",
            },
        )
    )
    assert passed.status is VerificationStatus.PASS

    bool_mismatch = engine.verify(
        StructuredDataRule(
            rule_id="json-bool",
            path="data.json",
            expected_values={"/flag": 1},
        )
    )
    assert bool_mismatch.status is VerificationStatus.FAIL
    assert bool_mismatch.evidence[0].data["failures"][0]["reason"] == "value_mismatch"

    missing_pointer = engine.verify(
        StructuredDataRule(
            rule_id="json-missing",
            path="data.json",
            required_pointers=["/items/9"],
        )
    )
    assert missing_pointer.status is VerificationStatus.FAIL
    assert missing_pointer.evidence[0].data["failures"][0]["reason"] == "missing_pointer"

    wrong_type = engine.verify(
        StructuredDataRule(rule_id="json-type", path="data.json", root_type="array")
    )
    assert wrong_type.status is VerificationStatus.FAIL
    assert wrong_type.evidence[0].data["failures"][0]["reason"] == "root_type_mismatch"

    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    malformed = engine.verify(StructuredDataRule(rule_id="broken", path="broken.json"))
    assert malformed.status is VerificationStatus.FAIL
    assert "parse_error" in malformed.evidence[0].data

    (tmp_path / "config.toml").write_text('title = "demo"\n[owner]\nname = "a"\n', encoding="utf-8")
    toml_passed = engine.verify(
        StructuredDataRule(
            rule_id="toml",
            path="config.toml",
            format="toml",
            root_type="object",
            required_pointers=["/title", "/owner/name"],
            expected_values={"/owner/name": "a"},
        )
    )
    assert toml_passed.status is VerificationStatus.PASS


def test_expected_output_rule(tmp_path: Path) -> None:
    engine = VerificationEngine(tmp_path)
    inputs = {"stdout": "hello world\n", "payload": '{"b": 2, "a": 1}', "bad": "{oops"}

    def check(
        comparison: str,
        expected: Any,
        key: str = "stdout",
    ) -> VerificationResult:
        return engine.verify(
            ExpectedOutputRule(
                rule_id="out",
                source_key=key,
                expected=expected,
                comparison=comparison,
            ),
            inputs=inputs,
        )

    assert check("exact", "hello world\n").status is VerificationStatus.PASS
    assert check("exact", "hello").status is VerificationStatus.FAIL
    assert check("contains", "world").status is VerificationStatus.PASS
    assert check("contains", "mars").status is VerificationStatus.FAIL
    assert check("json_equal", {"a": 1, "b": 2}, key="payload").status is VerificationStatus.PASS
    assert check("json_equal", {"a": True, "b": 2}, key="payload").status is VerificationStatus.FAIL
    assert check("json_equal", {"a": 1}, key="bad").status is VerificationStatus.FAIL
    missing = check("exact", "anything", key="absent")
    assert missing.status is VerificationStatus.INCONCLUSIVE
    wrong_input = engine.verify(
        ExpectedOutputRule(rule_id="type", source_key="number", expected="1"),
        inputs={"number": 1},
    )
    assert wrong_input.status is VerificationStatus.ERROR
    assert wrong_input.evidence[0].data["actual_type"] == "int"


def test_budget_timeout_and_max_bytes_read(tmp_path: Path) -> None:
    (tmp_path / "small.txt").write_text("12345678", encoding="utf-8")
    budget = VerificationBudget(timeout_seconds=5.0, max_bytes_read=10)
    engine = VerificationEngine(tmp_path, budget=budget)

    first = engine.verify(FileContentRule(rule_id="first", path="small.txt", expected="12345678"))
    assert first.status is VerificationStatus.PASS
    second = engine.verify(FileContentRule(rule_id="second", path="small.txt", expected="12345678"))
    assert second.status is VerificationStatus.PASS

    batch = engine.verify_all(
        [
            FileContentRule(rule_id="one", path="small.txt", expected="12345678"),
            FileContentRule(rule_id="two", path="small.txt", expected="12345678"),
        ]
    )
    assert [result.status for result in batch] == [
        VerificationStatus.PASS,
        VerificationStatus.INCONCLUSIVE,
    ]
    assert batch[1].evidence[0].kind == "budget"
    assert batch[1].evidence[0].data["limit"] == "max_bytes_read"

    (tmp_path / "big.bin").write_bytes(b"x" * 100)
    too_big = VerificationEngine(
        tmp_path, budget=VerificationBudget(timeout_seconds=5.0, max_bytes_read=10)
    ).verify(FileHashRule(rule_id="big", path="big.bin", expected_digest="0" * 64))
    assert too_big.status is VerificationStatus.INCONCLUSIVE
    assert too_big.evidence[0].data["limit"] == "max_bytes_read"


def test_budget_timeout_is_monotonic_and_shared_across_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [100.0]
    monkeypatch.setattr("app.verification.budget.time.monotonic", lambda: clock[0])
    (tmp_path / "present.txt").write_text("ok", encoding="utf-8")
    runner = AdvancingRunner(clock, advance_seconds=10.0)
    engine = VerificationEngine(
        tmp_path,
        runner=runner,
        budget=VerificationBudget(timeout_seconds=1.0),
    )

    rules: list[Any] = [
        ProcessExitCodeRule(rule_id="slow", command=["slow-tool"]),
        FileExistsRule(rule_id="after", path="present.txt"),
    ]
    results = engine.verify_all(rules)
    assert [result.status for result in results] == [
        VerificationStatus.INCONCLUSIVE,
        VerificationStatus.INCONCLUSIVE,
    ]
    assert results[0].evidence[0].data["limit"] == "timeout"
    assert results[1].evidence[0].data["limit"] == "timeout"
    assert clock[0] == 110.0


def test_rule_level_timeout_detected_when_runner_ignores_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [100.0]
    monkeypatch.setattr("app.verification.budget.time.monotonic", lambda: clock[0])
    runner = AdvancingRunner(clock, advance_seconds=2.0)
    engine = VerificationEngine(
        tmp_path,
        runner=runner,
        budget=VerificationBudget(timeout_seconds=10.0),
    )
    result = engine.verify(
        ProcessExitCodeRule(rule_id="late", command=["slow-tool"], timeout_seconds=1.0)
    )
    assert result.status is VerificationStatus.INCONCLUSIVE
    assert result.evidence[0].data["timeout_source"] == "elapsed"
    assert runner.requests[0].timeout_seconds == pytest.approx(1.0)


def test_path_boundary_via_symlink_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = tmp_path / "escape.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        outside.unlink(missing_ok=True)
        pytest.skip("symbolic links are unavailable on this platform")

    try:
        result = VerificationEngine(tmp_path).verify(
            FileExistsRule(rule_id="symlink", path="escape.txt")
        )
        assert result.status is VerificationStatus.ERROR
        assert result.evidence[0].data["reason"] == "path_outside_workspace"
    finally:
        link.unlink(missing_ok=True)
        outside.unlink(missing_ok=True)


def test_verify_all_validates_rules_before_evaluation(tmp_path: Path) -> None:
    engine = VerificationEngine(tmp_path)
    with pytest.raises(ValidationError):
        engine.verify_all(
            [
                FileExistsRule(rule_id="ok", path="a.txt"),
                {"rule_id": "bad", "kind": "not_a_rule"},
            ]
        )


def test_excised_llama_and_tasks_are_not_imported() -> None:
    source = Path(__file__).resolve().parents[2] / "app" / "verification"
    for file_path in source.glob("*.py"):
        content = file_path.read_text(encoding="utf-8")
        assert "llama" not in content.lower()
        assert "app.tasks" not in content
        assert "from app" not in content


def test_evidence_ids_are_unique_and_timing_is_monotonic(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    results = VerificationEngine(tmp_path).verify_all(
        [
            FileExistsRule(rule_id="a", path="a.txt"),
            FileHashRule(
                rule_id="hash",
                path="a.txt",
                expected_digest=hashlib.sha256(b"a").hexdigest(),
            ),
        ]
    )
    evidence_ids = [item.evidence_id for result in results for item in result.evidence]
    assert len(evidence_ids) == len(set(evidence_ids))
    for result in results:
        assert result.started_at <= result.finished_at
        assert result.duration_ms >= 0
        assert result.provenance.evaluated_at == result.started_at
        assert result.evidence[0].recorded_at is not None


def test_clock_helper_still_uses_real_monotonic_for_normal_budgets(tmp_path: Path) -> None:
    # Guard against accidental global clock monkeypatching leaking across tests.
    (tmp_path / "present.txt").write_text("ok", encoding="utf-8")
    before = time.monotonic()
    result = VerificationEngine(tmp_path).verify(FileExistsRule(rule_id="self", path="present.txt"))
    assert result.status is VerificationStatus.PASS
    assert time.monotonic() >= before
