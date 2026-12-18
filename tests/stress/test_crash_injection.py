"""Systematic crash-injection acceptance across every durable write boundary.

Each boundary that durably writes task events, checkpoint documents, or both is
crashed with ``os._exit`` inside a real child process, so nothing after the
boundary (cleanup handlers, buffered streams, event loops) runs. The parent
then verifies the three invariants the architecture requires:

1. the canonical JSONL event store stays complete, readable, and uncorrupted;
2. RecoveryController produces the conservative decision required for the
   observed event/checkpoint state without mutating anything;
3. a restart resume never re-executes uncertain non-repeatable work, and
   repeatable work is executed exactly once per attempt.

Boundary ordering note: the executor claims the checkpoint (canonical event,
then derived document) *before* transitioning the task to RUNNING, and starts
the step loop afterwards. Crashes before the RUNNING transition therefore leave
a READY task whose execution had not started, and a restart may safely claim
and run from the beginning; crashes after the RUNNING transition are the ones
that require conservative reconciliation decisions.
"""

from __future__ import annotations

import asyncio
import json
import multiprocessing
import os
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from app.agent import AgentCore, ExecutionPlan, OwnershipLease, PlanStep
from app.persistence import EventStore
from app.recovery import RecoveryAction, RecoveryController
from app.tasks import CheckpointStore, TaskStatus
from app.tools import ToolContract, ToolRegistry, ToolRisk

CRASH_EXIT_CODE = 70
TORN_TAIL_EXIT_CODE = 71


class ProbeArguments(BaseModel):
    note: str = ""


class ProbeResult(BaseModel):
    ok: bool = True
    note: str = ""


def _probe_contract() -> ToolContract:
    return ToolContract(
        name="test.probe",
        version="1.0.0",
        description="read-only probe used by crash-injection acceptance tests",
        args_model=ProbeArguments,
        result_model=ProbeResult,
        risk=ToolRisk.READ_ONLY,
    )


def _register_probe(
    registry: ToolRegistry,
    invocations_path: Path,
    *,
    exit_after_invoke: bool = False,
    release_event: Any = None,
    release_timeout: float = 30.0,
    torn_tail_path: Path | None = None,
) -> None:
    def handler(arguments: ProbeArguments, context: Any) -> ProbeResult:
        with invocations_path.open("a", encoding="utf-8") as stream:
            stream.write("invoked\n")
            stream.flush()
            os.fsync(stream.fileno())
        if release_event is not None:
            release_event.wait(timeout=release_timeout)
        if torn_tail_path is not None:
            with torn_tail_path.open("ab") as stream:
                stream.write(b'{"event_id": "torn-tail", "event_type": "task.step_torn"')
            os._exit(TORN_TAIL_EXIT_CODE)
        if exit_after_invoke:
            os._exit(CRASH_EXIT_CODE)
        return ProbeResult(note=arguments.note)

    registry.register(_probe_contract(), handler)


def _make_plan(task_id: str, *, repeatable: bool) -> ExecutionPlan:
    return ExecutionPlan(
        objective="probe objective",
        metadata={"task_id": task_id},
        steps=[
            PlanStep(
                step_id="meta",
                tool_name="test.probe",
                arguments={"note": "crash-injection"},
                repeatable=repeatable,
            )
        ],
    )


def _ready_task(core: AgentCore, plan: ExecutionPlan, task_id: str) -> None:
    task = core.submit("probe objective", task_id=task_id)
    task = core.repository.transition(
        task.task_id, TaskStatus.ANALYZING, expected_version=task.version
    )
    task = core.repository.transition(
        task.task_id, TaskStatus.PLANNING, expected_version=task.version
    )
    task = core.repository.update_plan(
        task.task_id, plan.model_dump(mode="json"), expected_version=task.version
    )
    core.repository.transition(task.task_id, TaskStatus.READY, expected_version=task.version)


def _install_boundary_patches(spec: dict[str, Any]) -> None:
    """Patch durable write primitives so the child exits inside one boundary."""

    import errno

    import app.persistence.jsonl as jsonl_module
    import app.tasks.checkpoints as checkpoints_module

    boundary = spec["boundary"]
    original_append = jsonl_module.JsonlRecordStore.append_unlocked
    original_write = checkpoints_module._atomic_write

    event_spec = boundary.get("event")
    file_spec = boundary.get("file")

    def patched_append(store: Any, record: Any) -> Any:
        if event_spec is not None and record.event_type == event_spec["event_type"]:
            event_spec["seen"] = event_spec.get("seen", 0) + 1
            if event_spec["seen"] >= event_spec.get("occurrence", 1):
                if boundary.get("raise_enospc"):
                    raise OSError(errno.ENOSPC, "simulated disk full at event append")
                if event_spec.get("phase") == "before":
                    os._exit(CRASH_EXIT_CODE)
                appended = original_append(store, record)
                os._exit(CRASH_EXIT_CODE)
                return appended
        return original_append(store, record)

    def patched_write(path: Any, content: str) -> None:
        if file_spec is not None:
            try:
                document = json.loads(content)
                matched = all(
                    document.get(field) == value for field, value in file_spec["fields"].items()
                )
            except (json.JSONDecodeError, AttributeError, TypeError):
                matched = False
            if matched:
                file_spec["seen"] = file_spec.get("seen", 0) + 1
                if file_spec["seen"] >= file_spec.get("occurrence", 1):
                    if file_spec.get("phase") == "before":
                        os._exit(CRASH_EXIT_CODE)
                    original_write(path, content)
                    os._exit(CRASH_EXIT_CODE)
        original_write(path, content)

    jsonl_module.JsonlRecordStore.append_unlocked = patched_append  # type: ignore[method-assign]
    checkpoints_module._atomic_write = patched_write  # type: ignore[assignment]


def _crash_child(spec_path: str) -> None:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    boundary = spec["boundary"]
    _install_boundary_patches(spec)
    events_path = Path(spec["events"])
    checkpoints_dir = Path(spec["checkpoints"])
    events = EventStore(events_path)
    checkpoints = CheckpointStore(checkpoints_dir, events)
    registry = ToolRegistry(events)
    _register_probe(
        registry,
        Path(spec["invocations"]),
        exit_after_invoke=bool(boundary.get("tool_exit")),
        torn_tail_path=events_path if boundary.get("torn_tail") else None,
    )
    core = AgentCore(events, checkpoints, registry, workspace_root=spec["workspace"])
    plan = _make_plan(spec["task_id"], repeatable=spec["repeatable"])
    _ready_task(core, plan, spec["task_id"])
    asyncio.run(
        core.executor.execute(
            # Default lease identity embeds the child PID, which is what lets
            # the restarted parent prove the holder is gone and reclaim.
            spec["task_id"],
            plan,
            ownership=OwnershipLease.create(seconds=120),
        )
    )
    os._exit(1)


def _spawn_crash_child(
    root: Path,
    boundary: dict[str, Any],
    *,
    repeatable: bool,
    task_id: str = "crash-task",
) -> None:
    spec: dict[str, Any] = {
        "events": str(root / "events.jsonl"),
        "checkpoints": str(root / "checkpoints"),
        "workspace": str(root / "workspace"),
        "invocations": str(root / "invocations.log"),
        "task_id": task_id,
        "repeatable": repeatable,
        "boundary": boundary,
    }
    root.mkdir(parents=True, exist_ok=True)
    spec_path = root / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    process = multiprocessing.Process(target=_crash_child, args=(str(spec_path),))
    process.start()
    process.join(timeout=60)
    assert not process.is_alive(), "crash child did not exit in time"
    if boundary.get("raise_enospc"):
        expected = 1  # the executor fails the task closed instead of crashing
    elif boundary.get("torn_tail"):
        expected = TORN_TAIL_EXIT_CODE
    else:
        expected = CRASH_EXIT_CODE
    assert process.exitcode == expected, (
        f"boundary {boundary} did not fire: exitcode {process.exitcode}"
    )


def _fresh_core(root: Path) -> AgentCore:
    events = EventStore(root / "events.jsonl")
    checkpoints = CheckpointStore(root / "checkpoints", events)
    registry = ToolRegistry(events)
    _register_probe(registry, root / "invocations.log")
    return AgentCore(events, checkpoints, registry, workspace_root=root / "workspace")


def _reconcile(root: Path) -> Any:
    events = EventStore(root / "events.jsonl")
    report = RecoveryController(events, CheckpointStore(root / "checkpoints", events))
    return report.reconcile(dry_run=True)


def _tool_invocations(root: Path) -> int:
    path = root / "invocations.log"
    if not path.exists():
        return 0
    return len([line for line in path.read_text(encoding="utf-8").splitlines() if line])


def _task_status(root: Path, task_id: str) -> TaskStatus:
    events = EventStore(root / "events.jsonl")
    return (
        AgentCore(
            events,
            CheckpointStore(root / "checkpoints", events),
            ToolRegistry(events),
        )
        .repository.get(task_id)
        .status
    )


def _event_types(root: Path) -> list[str]:
    return [event.event_type for event in EventStore(root / "events.jsonl").list_records()]


def _assert_store_integrity(root: Path, *, torn: bool = False) -> None:
    stats = EventStore(root / "events.jsonl").stats()
    assert stats.corrupt_records == 0
    assert stats.truncated_tail is torn


def _single_task_report(root: Path, task_id: str) -> Any:
    report = _reconcile(root)
    entries = [entry for entry in report.tasks if entry.task_id == task_id]
    assert len(entries) == 1
    return entries[0]


def _resume(root: Path, task_id: str, *, repeatable: bool) -> Any:
    """Restart like a real operator: reload the persisted plan from canonical history."""

    del repeatable
    events = EventStore(root / "events.jsonl")
    checkpoints = CheckpointStore(root / "checkpoints", events)
    registry = ToolRegistry(events)
    _register_probe(registry, root / "invocations.log")
    core = AgentCore(events, checkpoints, registry, workspace_root=root / "workspace")
    task = core.repository.get(task_id)
    assert task.plan is not None
    plan = ExecutionPlan.model_validate(task.plan)
    return asyncio.run(core.resume(task_id, plan))


@pytest.mark.parametrize("repeatable", [True, False], ids=["repeatable", "non-repeatable"])
def test_crash_before_first_checkpoint_write_restarts_cleanly(tmp_path: Path, repeatable: bool):
    boundary = {"event": {"event_type": "task.checkpoint_recorded", "phase": "before"}}
    _spawn_crash_child(tmp_path, boundary, repeatable=repeatable)

    _assert_store_integrity(tmp_path)
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.status is TaskStatus.READY
    assert entry.has_checkpoint is False
    assert entry.action is RecoveryAction.NONE
    assert _tool_invocations(tmp_path) == 0

    result = _resume(tmp_path, "crash-task", repeatable=repeatable)
    assert result.succeeded is True
    assert _tool_invocations(tmp_path) == 1
    assert _task_status(tmp_path, "crash-task") is TaskStatus.COMPLETED
    completed = [item for item in _event_types(tmp_path) if item == "task.step_completed"]
    assert completed == ["task.step_completed"]


@pytest.mark.parametrize("repeatable", [True, False], ids=["repeatable", "non-repeatable"])
def test_crash_after_claim_event_before_file_rebuilds_checkpoint_safely(
    tmp_path: Path, repeatable: bool
):
    boundary = {"event": {"event_type": "task.checkpoint_recorded", "phase": "after"}}
    _spawn_crash_child(tmp_path, boundary, repeatable=repeatable)

    _assert_store_integrity(tmp_path)
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.status is TaskStatus.READY
    issue_kinds = {issue.kind.value for issue in entry.issues}
    assert "missing_checkpoint" in issue_kinds
    assert _tool_invocations(tmp_path) == 0

    result = _resume(tmp_path, "crash-task", repeatable=repeatable)
    assert result.succeeded is True
    assert _tool_invocations(tmp_path) == 1
    assert _task_status(tmp_path, "crash-task") is TaskStatus.COMPLETED
    final = _single_task_report(tmp_path, "crash-task")
    assert final.action is RecoveryAction.NONE
    assert not final.requires_human_reconciliation


@pytest.mark.parametrize("repeatable", [True, False], ids=["repeatable", "non-repeatable"])
def test_crash_after_claim_file_before_running_resumes_cleanly(tmp_path: Path, repeatable: bool):
    boundary = {"file": {"fields": {"active_step_id": None}, "phase": "after", "occurrence": 1}}
    _spawn_crash_child(tmp_path, boundary, repeatable=repeatable)

    _assert_store_integrity(tmp_path)
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.status is TaskStatus.READY
    assert entry.action is RecoveryAction.NONE
    assert _tool_invocations(tmp_path) == 0

    result = _resume(tmp_path, "crash-task", repeatable=repeatable)
    assert result.succeeded is True
    assert _tool_invocations(tmp_path) == 1
    assert _task_status(tmp_path, "crash-task") is TaskStatus.COMPLETED


@pytest.mark.parametrize("repeatable", [True, False], ids=["repeatable", "non-repeatable"])
def test_crash_around_step_started_event_resumes_without_early_execution(
    tmp_path: Path, repeatable: bool
):
    for phase in ("before", "after"):
        root = tmp_path / f"ws-{phase}"
        boundary = {"event": {"event_type": "task.step_started", "phase": phase}}
        _spawn_crash_child(root, boundary, repeatable=repeatable)

        _assert_store_integrity(root)
        entry = _single_task_report(root, "crash-task")
        assert entry.status is TaskStatus.RUNNING
        assert entry.action is RecoveryAction.RESUME_PENDING
        assert entry.auto_recoverable is True
        assert _tool_invocations(root) == 0

        result = _resume(root, "crash-task", repeatable=repeatable)
        assert result.succeeded is True
        assert _tool_invocations(root) == 1
        assert _task_status(root, "crash-task") is TaskStatus.COMPLETED
        started = [item for item in _event_types(root) if item == "task.step_started"]
        completed = [item for item in _event_types(root) if item == "task.step_completed"]
        assert len(completed) == 1
        assert len(started) == (2 if phase == "after" else 1)


def test_crash_after_active_checkpoint_event_before_file_requires_review(tmp_path: Path):
    boundary = {
        "event": {"event_type": "task.checkpoint_recorded", "phase": "after", "occurrence": 2}
    }
    _spawn_crash_child(tmp_path, boundary, repeatable=True)

    _assert_store_integrity(tmp_path)
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.status is TaskStatus.RUNNING
    assert entry.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    issue_kinds = {issue.kind.value for issue in entry.issues}
    assert "boundary_mismatch" in issue_kinds
    assert _tool_invocations(tmp_path) == 0

    result = _resume(tmp_path, "crash-task", repeatable=True)
    assert result.reconciliation_required is True
    assert result.error is not None
    assert result.error.code.value == "reconciliation_required"
    assert _tool_invocations(tmp_path) == 0
    assert _task_status(tmp_path, "crash-task") is TaskStatus.RUNNING


def test_crash_after_active_checkpoint_file_repeatable_resumes_exactly_once(tmp_path: Path):
    boundary = {"file": {"fields": {"active_step_id": "meta"}, "phase": "after"}}
    _spawn_crash_child(tmp_path, boundary, repeatable=True)

    _assert_store_integrity(tmp_path)
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.status is TaskStatus.RUNNING
    assert entry.action is RecoveryAction.RESTART_REPEATABLE
    assert entry.auto_recoverable is True
    assert _tool_invocations(tmp_path) == 0

    result = _resume(tmp_path, "crash-task", repeatable=True)
    assert result.succeeded is True
    assert _tool_invocations(tmp_path) == 1
    assert _task_status(tmp_path, "crash-task") is TaskStatus.COMPLETED


def test_crash_after_active_checkpoint_file_non_repeatable_requires_review(tmp_path: Path):
    boundary = {"file": {"fields": {"active_step_id": "meta"}, "phase": "after"}}
    _spawn_crash_child(tmp_path, boundary, repeatable=False)

    _assert_store_integrity(tmp_path)
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
    assert entry.resume_decision.value == "inspect_interrupted"
    assert _tool_invocations(tmp_path) == 0

    result = _resume(tmp_path, "crash-task", repeatable=False)
    assert result.reconciliation_required is True
    assert _tool_invocations(tmp_path) == 0
    assert _task_status(tmp_path, "crash-task") is TaskStatus.RUNNING


def test_crash_during_live_tool_call_never_repeats_non_repeatable_step(tmp_path: Path):
    boundary = {"tool_exit": True}
    _spawn_crash_child(tmp_path, boundary, repeatable=False)

    _assert_store_integrity(tmp_path)
    assert _tool_invocations(tmp_path) == 1
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.status is TaskStatus.RUNNING
    assert entry.action is RecoveryAction.REQUIRE_HUMAN_REVIEW

    result = _resume(tmp_path, "crash-task", repeatable=False)
    assert result.reconciliation_required is True
    assert _tool_invocations(tmp_path) == 1, "uncertain non-repeatable work was repeated"
    assert _task_status(tmp_path, "crash-task") is TaskStatus.RUNNING


def test_crash_during_live_tool_call_repeatable_reexecutes_once(tmp_path: Path):
    boundary = {"tool_exit": True}
    _spawn_crash_child(tmp_path, boundary, repeatable=True)

    assert _tool_invocations(tmp_path) == 1
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.action is RecoveryAction.RESTART_REPEATABLE

    result = _resume(tmp_path, "crash-task", repeatable=True)
    assert result.succeeded is True
    assert _tool_invocations(tmp_path) == 2
    completed = [item for item in _event_types(tmp_path) if item == "task.step_completed"]
    assert completed == ["task.step_completed"]
    assert _task_status(tmp_path, "crash-task") is TaskStatus.COMPLETED


@pytest.mark.parametrize("repeatable", [True, False], ids=["repeatable", "non-repeatable"])
def test_crash_after_step_completed_event_replays_exactly_once(tmp_path: Path, repeatable: bool):
    """A canonical completion event is proof of success.

    The replay path must complete the derived checkpoint from the canonical
    event history without invoking the tool again. For non-repeatable steps the
    conservative gate still requires human review before the replay runs.
    """

    boundary = {"event": {"event_type": "task.step_completed", "phase": "after"}}
    _spawn_crash_child(tmp_path, boundary, repeatable=repeatable)

    _assert_store_integrity(tmp_path)
    assert _tool_invocations(tmp_path) == 1
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.status is TaskStatus.RUNNING
    if repeatable:
        assert entry.action is RecoveryAction.RESTART_REPEATABLE
        result = _resume(tmp_path, "crash-task", repeatable=True)
        assert result.succeeded is True
        assert _tool_invocations(tmp_path) == 1, "completed work must not run twice"
        completed = [item for item in _event_types(tmp_path) if item == "task.step_completed"]
        assert completed == ["task.step_completed"]
        assert _task_status(tmp_path, "crash-task") is TaskStatus.COMPLETED
    else:
        assert entry.action is RecoveryAction.REQUIRE_HUMAN_REVIEW
        assert entry.resume_decision.value == "inspect_interrupted"
        result = _resume(tmp_path, "crash-task", repeatable=False)
        assert result.reconciliation_required is True
        assert _tool_invocations(tmp_path) == 1, "uncertain work must not run twice"
        assert _task_status(tmp_path, "crash-task") is TaskStatus.RUNNING


def test_crash_after_completion_checkpoint_save_resumes_without_rerun(tmp_path: Path):
    boundary = {
        "file": {
            "fields": {"active_step_id": None, "last_completed_step_id": "meta"},
            "phase": "after",
        }
    }
    _spawn_crash_child(tmp_path, boundary, repeatable=True)

    _assert_store_integrity(tmp_path)
    assert _tool_invocations(tmp_path) == 1
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.action is RecoveryAction.RESUME_PENDING
    assert entry.auto_recoverable is True

    result = _resume(tmp_path, "crash-task", repeatable=True)
    assert result.succeeded is True
    assert _tool_invocations(tmp_path) == 1, "completed work must not run twice"
    assert _task_status(tmp_path, "crash-task") is TaskStatus.COMPLETED


def test_torn_event_tail_is_ignored_and_repaired_by_next_append(tmp_path: Path):
    boundary = {"torn_tail": True}
    _spawn_crash_child(tmp_path, boundary, repeatable=True)

    _assert_store_integrity(tmp_path, torn=True)
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.action is RecoveryAction.RESTART_REPEATABLE

    events = EventStore(tmp_path / "events.jsonl")
    marker = events.append_event(event_type="test.marker", payload={"repair": True})
    assert marker.event_id
    _assert_store_integrity(tmp_path, torn=False)

    result = _resume(tmp_path, "crash-task", repeatable=True)
    assert result.succeeded is True
    # The torn record was never a valid completion event, so the repeatable
    # step legitimately executes again exactly once.
    assert _tool_invocations(tmp_path) == 2
    completed = [item for item in _event_types(tmp_path) if item == "task.step_completed"]
    assert completed == ["task.step_completed"]


def test_disk_full_during_active_checkpoint_event_fails_task_closed(tmp_path: Path):
    boundary = {
        "event": {"event_type": "task.checkpoint_recorded", "phase": "after", "occurrence": 2},
        "raise_enospc": True,
    }
    _spawn_crash_child(tmp_path, boundary, repeatable=True)

    _assert_store_integrity(tmp_path)
    assert _task_status(tmp_path, "crash-task") is TaskStatus.FAILED
    entry = _single_task_report(tmp_path, "crash-task")
    assert entry.action is RecoveryAction.NONE
    assert not entry.requires_human_reconciliation
    assert _tool_invocations(tmp_path) == 0
