from pathlib import Path

import pytest

from app.agent import AgentCore, ExecutionPlan, OwnershipLease, PlanStep
from app.persistence import EventStore
from app.tasks import CheckpointRecord, CheckpointStore, TaskStatus
from app.tools import build_readonly_registry


@pytest.mark.anyio
async def test_active_checkpoint_lease_blocks_second_executor(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path)
    task = core.submit("inspect", task_id="owned-task")
    task = core.repository.transition(
        task.task_id, TaskStatus.ANALYZING, expected_version=task.version
    )
    task = core.repository.transition(
        task.task_id, TaskStatus.PLANNING, expected_version=task.version
    )
    plan = ExecutionPlan(
        objective="inspect",
        metadata={"task_id": task.task_id},
        steps=[
            PlanStep(
                step_id="meta",
                tool_name="filesystem.file_metadata",
                arguments={"path": "."},
            )
        ],
    )
    task = core.repository.update_plan(
        task.task_id, plan.model_dump(mode="json"), expected_version=task.version
    )
    task = core.repository.transition(task.task_id, TaskStatus.READY, expected_version=task.version)
    lease = OwnershipLease.create("other-executor", seconds=120)
    checkpoints.save(
        CheckpointRecord(
            task_id=task.task_id,
            pending_step_ids=["meta"],
            owner_id=lease.owner_id,
            lease_expires_at=lease.expires_at,
        )
    )

    result = await core.run(task.task_id, plan)

    assert not result.succeeded
    assert result.error is not None
    assert result.error.code.value == "internal_error"
    assert not any(event.event_type == "tool.invocation" for event in events.list_records())
    persisted = checkpoints.load(task.task_id)
    assert persisted.owner_id == "other-executor"
