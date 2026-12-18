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
    assert result.error.code.value == "ownership_error"
    assert result.status is TaskStatus.READY
    assert not any(event.event_type == "tool.invocation" for event in events.list_records())
    persisted = checkpoints.load(task.task_id)
    assert persisted.owner_id == "other-executor"


def test_owned_checkpoint_save_rejects_stale_lease_without_mutation(tmp_path: Path):
    from datetime import UTC, datetime, timedelta

    from app.tasks import CheckpointClaimError

    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    original = checkpoints.claim(
        CheckpointRecord(task_id="fenced", pending_step_ids=["step"]),
        owner_id="owner-a",
        lease_id="lease-a",
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
    )
    before = len(events.list_records())

    with pytest.raises(CheckpointClaimError):
        checkpoints.save_owned(
            original.model_copy(update={"pending_step_ids": []}),
            owner_id="owner-b",
            lease_id="lease-b",
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )

    assert checkpoints.load("fenced").pending_step_ids == ["step"]
    assert len(events.list_records()) == before


def test_expired_checkpoint_lease_can_be_reclaimed_but_old_lease_is_fenced(tmp_path: Path):
    from datetime import UTC, datetime, timedelta

    from app.tasks import CheckpointClaimError

    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    expired_at = datetime.now(UTC) - timedelta(seconds=1)
    checkpoints.save(
        CheckpointRecord(
            task_id="reclaim",
            pending_step_ids=["step"],
            owner_id="old-owner",
            lease_id="old-lease",
            lease_expires_at=expired_at,
        )
    )
    reclaimed = checkpoints.claim(
        CheckpointRecord(task_id="reclaim", pending_step_ids=[]),
        owner_id="new-owner",
        lease_id="new-lease",
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
    )

    assert reclaimed.owner_id == "new-owner"
    assert reclaimed.lease_id == "new-lease"
    with pytest.raises(CheckpointClaimError):
        checkpoints.save_owned(
            reclaimed.model_copy(update={"pending_step_ids": ["stale"]}),
            owner_id="old-owner",
            lease_id="old-lease",
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )
    # Reclaiming ownership preserves canonical pending work; it does not replace state
    # with the caller's freshly constructed template.
    assert checkpoints.load("reclaim").pending_step_ids == ["step"]
