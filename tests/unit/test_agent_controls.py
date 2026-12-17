from pathlib import Path

import pytest

from app.agent import AgentCore, ExecutionPlan, PlanStep
from app.agent.policy import ExecutionPolicy
from app.persistence import EventStore
from app.tasks import CheckpointStore, TaskStatus
from app.tools import build_readonly_registry
from app.verification import ExpectedOutputRule


def make_core(tmp_path: Path, *, policy: ExecutionPolicy | None = None) -> AgentCore:
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    return AgentCore(
        events,
        checkpoints,
        registry,
        workspace_root=tmp_path,
        policy=policy,
    )


def make_plan(task_id: str, *, final_verification=None) -> ExecutionPlan:
    return ExecutionPlan(
        objective="inspect workspace",
        metadata={"task_id": task_id},
        steps=[
            PlanStep(
                step_id="meta",
                tool_name="filesystem.file_metadata",
                arguments={"path": "."},
            )
        ],
        final_verification=final_verification or [],
    )


@pytest.mark.anyio
async def test_approval_gate_persists_awaiting_approval_and_requires_explicit_grant(tmp_path: Path):
    core = make_core(tmp_path, policy=ExecutionPolicy(require_plan_approval=True))
    task = core.submit("inspect", task_id="approval-task")
    plan = make_plan(task.task_id)

    waiting = await core.run(task.task_id, plan)

    assert waiting.status is TaskStatus.AWAITING_APPROVAL
    assert not waiting.succeeded
    assert core.task(task.task_id).status is TaskStatus.AWAITING_APPROVAL
    assert not any(event.event_type == "tool.invocation" for event in core.events.list_records())

    result = await core.resume(task.task_id, plan, approval_granted=True)

    assert result.succeeded
    assert result.status is TaskStatus.COMPLETED


@pytest.mark.anyio
async def test_final_verification_failure_prevents_completion(tmp_path: Path):
    core = make_core(tmp_path)
    task = core.submit("inspect", task_id="final-fail-task")
    plan = make_plan(
        task.task_id,
        final_verification=[
            ExpectedOutputRule(
                rule_id="must-match",
                source_key="missing",
                expected="yes",
            )
        ],
    )

    result = await core.run(task.task_id, plan)

    assert not result.succeeded
    assert result.status is TaskStatus.FAILED
    assert result.error is not None
    assert result.error.code.value == "verification_failed"


@pytest.mark.anyio
async def test_budget_usage_is_persisted_in_checkpoint(tmp_path: Path):
    core = make_core(tmp_path)
    task = core.submit("inspect", task_id="budget-persist-task")
    plan = make_plan(task.task_id)

    result = await core.run(task.task_id, plan)

    assert result.succeeded
    checkpoint = core.checkpoints.load(task.task_id)
    assert checkpoint.budget_usage["steps_executed"] == 1
    assert checkpoint.budget_usage["tool_calls"] == 1
