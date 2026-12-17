from pathlib import Path

import pytest

from app.agent import AgentCore, ExecutionPlan, PlanStep
from app.persistence import EventStore
from app.tasks import CheckpointStore, TaskStatus
from app.tools import build_readonly_registry


@pytest.mark.anyio
async def test_cancelled_execution_does_not_run_pending_steps(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path)
    task = core.submit("cancel", task_id="cancel-task")
    plan = ExecutionPlan(
        objective="cancel",
        metadata={"task_id": task.task_id},
        steps=[
            PlanStep(step_id="one", tool_name="filesystem.file_metadata", arguments={"path": "."})
        ],
    )
    core.request_cancel(task.task_id)

    result = await core.run(task.task_id, plan)

    assert result.status is TaskStatus.CANCELLED
    assert not any(event.event_type == "tool.invocation" for event in events.list_records())
