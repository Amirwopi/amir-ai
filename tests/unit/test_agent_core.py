from pathlib import Path

import pytest

from app.agent import AgentBudgets, AgentCore, ExecutionPlan, PlanStep
from app.execution_identity import idempotency_key, operation_id
from app.persistence import EventStore
from app.tasks import CheckpointRecord, CheckpointStore, TaskStatus
from app.tools import ToolCallRequest, build_readonly_registry


@pytest.mark.anyio
async def test_explicit_readonly_plan_executes_and_persists(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "note.txt").write_text("hello", encoding="utf-8")
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [root])
    core = AgentCore(events, checkpoints, registry, workspace_root=root)
    task = core.submit("read note", task_id="agent-task")
    plan = ExecutionPlan(
        objective="read note",
        metadata={"task_id": task.task_id},
        steps=[
            PlanStep(
                step_id="read",
                tool_name="filesystem.read_text_file",
                arguments={"path": "note.txt"},
            )
        ],
    )

    result = await core.run(task.task_id, plan)

    assert result.succeeded
    assert result.status is TaskStatus.COMPLETED
    assert result.completed_step_ids == ["read"]
    assert core.task(task.task_id).status is TaskStatus.COMPLETED
    assert any(event.event_type == "task.step_completed" for event in events.list_records())
    saved = checkpoints.load(task.task_id)
    assert saved.completed_idempotency_keys["read"] == idempotency_key(
        task.task_id, plan.plan_id, "read", {"path": "note.txt"}
    )


@pytest.mark.anyio
async def test_restart_resume_reuses_successful_step_without_duplicate_tool_execution(
    tmp_path: Path,
):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "note.txt").write_text("hello", encoding="utf-8")
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [root])
    core = AgentCore(events, checkpoints, registry, workspace_root=root)
    task = core.submit("restart", task_id="restart-task")
    plan = ExecutionPlan(
        objective="restart",
        metadata={"task_id": task.task_id},
        steps=[
            PlanStep(
                step_id="read",
                tool_name="filesystem.read_text_file",
                arguments={"path": "note.txt"},
            )
        ],
    )
    # Simulate a process boundary with a task left RUNNING while its completed
    # step identity and output remain durable on disk.
    task = core.repository.transition(
        task.task_id, TaskStatus.ANALYZING, expected_version=task.version
    )
    task = core.repository.transition(
        task.task_id, TaskStatus.PLANNING, expected_version=task.version
    )
    task = core.repository.update_plan(
        task.task_id, plan.model_dump(mode="json"), expected_version=task.version
    )
    task = core.repository.transition(task.task_id, TaskStatus.READY, expected_version=task.version)
    task = core.repository.transition(
        task.task_id, TaskStatus.RUNNING, expected_version=task.version
    )
    key = idempotency_key(task.task_id, plan.plan_id, "read", {"path": "note.txt"})
    op_id = operation_id(task.task_id, plan.plan_id, "read", 1)
    existing = registry.invoke(
        ToolCallRequest(
            tool_name="filesystem.read_text_file",
            arguments={"path": "note.txt"},
            task_id=task.task_id,
            operation_id=op_id,
            idempotency_key=key,
        )
    )
    assert existing.succeeded
    checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            pending_step_ids=[],
            last_completed_step_id="read",
            completed_outputs={"read": existing.result or {}},
            completed_operation_ids={"read": op_id},
            completed_idempotency_keys={"read": key},
        )
    )
    reopened_events = EventStore(tmp_path / "events.jsonl")
    reopened_checkpoints = CheckpointStore(tmp_path / "checkpoints", reopened_events)
    reopened_registry = build_readonly_registry(reopened_events, [root])
    reopened = AgentCore(
        reopened_events, reopened_checkpoints, reopened_registry, workspace_root=root
    )

    result = await reopened.resume(task.task_id, plan)

    assert result.succeeded
    tool_events = [
        event for event in reopened_events.list_records() if event.event_type == "tool.invocation"
    ]
    assert len(tool_events) == 1
    assert reopened_checkpoints.load(task.task_id).completed_idempotency_keys["read"]


@pytest.mark.anyio
async def test_invalid_plan_fails_before_tool_invocation(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path)
    task = core.submit("invalid", task_id="invalid-task")
    plan = ExecutionPlan(
        objective="invalid",
        metadata={"task_id": task.task_id},
        steps=[
            PlanStep(
                step_id="a",
                tool_name="filesystem.file_metadata",
                arguments={"path": "."},
                depends_on=["missing"],
            )
        ],
    )

    result = await core.run(task.task_id, plan)

    assert not result.succeeded
    assert result.status is TaskStatus.FAILED
    assert not any(event.event_type == "tool.invocation" for event in events.list_records())


@pytest.mark.anyio
async def test_tool_budget_stops_before_execution(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(
        events,
        checkpoints,
        registry,
        workspace_root=tmp_path,
        budgets=AgentBudgets(max_tool_calls=1, max_steps=1),
    )
    task = core.submit("budget", task_id="budget-task")
    plan = ExecutionPlan(
        objective="budget",
        metadata={"task_id": task.task_id},
        steps=[
            PlanStep(step_id="one", tool_name="filesystem.file_metadata", arguments={"path": "."}),
            PlanStep(step_id="two", tool_name="filesystem.file_metadata", arguments={"path": "."}),
        ],
    )

    result = await core.run(task.task_id, plan)

    assert not result.succeeded
    assert result.status is TaskStatus.FAILED
    assert (
        len([event for event in events.list_records() if event.event_type == "tool.invocation"])
        <= 1
    )
