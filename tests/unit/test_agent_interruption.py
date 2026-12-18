"""Interruption-boundary acceptance: cancel/pause honor at the earliest safe point.

Control signals are cooperative, but they must be honored at the earliest safe
boundary after a blocking synchronous handler returns — not only at the top of
the next step loop. The step outcome is always durably recorded first, so
interrupted work is neither silently lost nor repeated. Interruptions are
injected through ``AgentCore.request_pause``/``request_cancel`` from inside the
running handler, mirroring a concurrent UI/API caller.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.agent import AgentCore, ExecutionPlan, PlanStep
from app.persistence import EventStore
from app.tasks import CheckpointStore, TaskStatus
from app.tools import ToolContract, ToolErrorCode, ToolExecutionError, ToolRegistry, ToolRisk


class ProbeArguments(BaseModel):
    note: str = ""


class ProbeResult(BaseModel):
    ok: bool = True
    note: str = ""


class _Probe:
    """Read-only probe whose handler can interrupt or fail under test control."""

    def __init__(self, events: EventStore) -> None:
        self.registry = ToolRegistry(events)
        self.invocations: list[str] = []
        self.interrupt_action: Callable[[], None] | None = None
        self.fail_call: str | None = None
        contract = ToolContract(
            name="test.interruptible_probe",
            version="1.0.0",
            description="read-only probe used by interruption-boundary tests",
            args_model=ProbeArguments,
            result_model=ProbeResult,
            error_codes=frozenset({ToolErrorCode.INTERNAL_ERROR}),
            risk=ToolRisk.READ_ONLY,
        )

        def handler(arguments: ProbeArguments, context: object) -> ProbeResult:
            self.invocations.append(arguments.note)
            if self.interrupt_action is not None:
                self.interrupt_action()
            if self.fail_call is not None and self.fail_call == arguments.note:
                raise ToolExecutionError(
                    ToolErrorCode.INTERNAL_ERROR, "probe failed under test control"
                )
            return ProbeResult(note=arguments.note)

        self.registry.register(contract, handler)


def _plan(steps: list[tuple[str, str]], task_id: str) -> ExecutionPlan:
    return ExecutionPlan(
        objective="interruptible objective",
        metadata={"task_id": task_id},
        steps=[
            PlanStep(
                step_id=step_id, tool_name="test.interruptible_probe", arguments={"note": note}
            )
            for step_id, note in steps
        ],
    )


def _core(tmp_path: Path, probe: _Probe) -> AgentCore:
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    return AgentCore(events, checkpoints, probe.registry, workspace_root=tmp_path)


def _ready(core: AgentCore, plan: ExecutionPlan, task_id: str) -> None:
    task = core.submit("interruptible objective", task_id=task_id)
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


def _checkpoints(tmp_path: Path) -> CheckpointStore:
    return CheckpointStore(tmp_path / "checkpoints", EventStore(tmp_path / "events.jsonl"))


@pytest.mark.anyio
async def test_cancel_during_tool_call_records_step_then_stops_closed(tmp_path: Path):
    probe = _Probe(EventStore(tmp_path / "events.jsonl"))
    core = _core(tmp_path, probe)
    plan = _plan([("one", "first"), ("two", "second")], "interrupt-task")
    _ready(core, plan, "interrupt-task")
    probe.interrupt_action = lambda: core.request_cancel("interrupt-task")

    result = await core.run("interrupt-task", plan)

    assert result.status is TaskStatus.CANCELLED
    assert result.error is not None
    assert result.error.code.value == "cancelled"
    assert probe.invocations == ["first"], "pending steps must not run after cancellation"
    events = EventStore(tmp_path / "events.jsonl").list_records()
    completed = [event for event in events if event.event_type == "task.step_completed"]
    assert [event.payload.get("step_id") for event in completed] == ["one"]
    assert any(event.event_type == "task.step_started" for event in events)
    assert not any(event.event_type == "task.step_failed" for event in events)
    stored = _checkpoints(tmp_path).load("interrupt-task")
    assert stored.completed_idempotency_keys.get("one") is not None
    assert "two" in stored.pending_step_ids
    assert core.repository.get("interrupt-task").status is TaskStatus.CANCELLED


@pytest.mark.anyio
async def test_pause_during_tool_call_persists_step_and_resumes(tmp_path: Path):
    probe = _Probe(EventStore(tmp_path / "events.jsonl"))
    core = _core(tmp_path, probe)
    plan = _plan([("one", "first"), ("two", "second")], "pause-task")
    _ready(core, plan, "pause-task")
    probe.interrupt_action = lambda: core.request_pause("pause-task")

    result = await core.run("pause-task", plan)

    assert result.status is TaskStatus.PAUSED
    assert probe.invocations == ["first"]
    stored = _checkpoints(tmp_path).load("pause-task")
    assert stored.completed_idempotency_keys.get("one") is not None
    assert stored.budget_usage.get("steps_executed") == 1, "usage must persist at the pause point"

    probe.interrupt_action = None
    resumed = await core.resume("pause-task", plan)

    assert resumed.succeeded is True
    assert resumed.status is TaskStatus.COMPLETED
    assert probe.invocations == ["first", "second"], "paused work resumes exactly where it stopped"


@pytest.mark.anyio
async def test_cancel_during_failing_tool_call_stops_cancelled_not_failed(tmp_path: Path):
    probe = _Probe(EventStore(tmp_path / "events.jsonl"))
    core = _core(tmp_path, probe)
    plan = _plan([("one", "first"), ("two", "second")], "cancel-fail-task")
    _ready(core, plan, "cancel-fail-task")
    probe.fail_call = "first"
    probe.interrupt_action = lambda: core.request_cancel("cancel-fail-task")

    result = await core.run("cancel-fail-task", plan)

    assert result.status is TaskStatus.CANCELLED
    assert probe.invocations == ["first"]
    events = EventStore(tmp_path / "events.jsonl").list_records()
    assert any(event.event_type == "task.step_failed" for event in events)
    status_events = [
        event
        for event in events
        if event.event_type == "task.status_changed" and event.payload.get("to") == "failed"
    ]
    assert status_events == [], "cancellation must win over failure at the interruption boundary"
    assert core.repository.get("cancel-fail-task").status is TaskStatus.CANCELLED


@pytest.mark.anyio
async def test_tool_failure_without_cancellation_still_fails_the_task(tmp_path: Path):
    probe = _Probe(EventStore(tmp_path / "events.jsonl"))
    core = _core(tmp_path, probe)
    plan = _plan([("one", "first"), ("two", "second")], "fail-task")
    _ready(core, plan, "fail-task")
    probe.fail_call = "first"

    result = await core.run("fail-task", plan)

    assert result.status is TaskStatus.FAILED
    assert result.error is not None
    assert result.error.code.value == "step_failed"
    assert result.error.step_id == "one"
    assert probe.invocations == ["first"]
