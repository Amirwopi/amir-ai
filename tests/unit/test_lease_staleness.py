"""Lease staleness acceptance: crashed owners must not block restart recovery."""

from __future__ import annotations

import multiprocessing
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.persistence import EventStore
from app.recovery import RecoveryController
from app.tasks import (
    CheckpointClaimError,
    CheckpointRecord,
    CheckpointStore,
    TaskRepository,
    TaskStatus,
    lease_holder_is_stale,
    process_is_alive,
)


def _dead_process_pid() -> int:
    process = multiprocessing.Process(target=_exit_immediately)
    process.start()
    process.join(timeout=10)
    assert process.exitcode == 0
    return process.pid


def _exit_immediately() -> None:
    return


def _store(tmp_path: Path) -> CheckpointStore:
    events = EventStore(tmp_path / "events.jsonl")
    return CheckpointStore(tmp_path / "checkpoints", events)


def _lease(pid: int, *, seconds: float = 60.0, lease_id: str = "lease") -> CheckpointRecord:
    return CheckpointRecord(
        task_id="stale-task",
        pending_step_ids=["step"],
        owner_id=f"pid-{pid}-{uuid.uuid4().hex[:12]}",
        lease_id=lease_id,
        lease_expires_at=datetime.now(UTC) + timedelta(seconds=seconds),
    )


def test_expired_lease_holder_is_stale(tmp_path: Path):
    record = _lease(_dead_process_pid(), seconds=-1.0)
    assert lease_holder_is_stale(record) is True


def test_dead_owner_process_makes_unexpired_lease_stale(tmp_path: Path):
    record = _lease(_dead_process_pid(), seconds=3600.0)
    assert lease_holder_is_stale(record) is True


def test_live_owner_process_keeps_lease_fresh(tmp_path: Path):
    record = _lease(process_id := __import__("os").getpid(), seconds=3600.0)
    assert process_is_alive(process_id) is True
    assert lease_holder_is_stale(record) is False


def test_foreign_owner_ids_only_stale_after_expiry(tmp_path: Path):
    foreign = CheckpointRecord(
        task_id="stale-task",
        owner_id="other-executor",
        lease_id="lease",
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    assert lease_holder_is_stale(foreign) is False
    expired = foreign.model_copy(
        update={"lease_expires_at": datetime.now(UTC) - timedelta(seconds=1)}
    )
    assert lease_holder_is_stale(expired) is True


def test_claim_reclaims_lease_of_dead_owner_process(tmp_path: Path):
    store = _store(tmp_path)
    dead_pid = _dead_process_pid()
    store.save(_lease(dead_pid, seconds=3600.0, lease_id="dead-lease"))

    reclaimed = store.claim(
        CheckpointRecord(task_id="stale-task", pending_step_ids=["step"]),
        owner_id="new-owner",
        lease_id="new-lease",
        lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
    )

    assert reclaimed.owner_id == "new-owner"
    assert reclaimed.lease_id == "new-lease"
    # Reclaim preserves canonical pending work from the stale document.
    assert reclaimed.pending_step_ids == ["step"]
    assert store.load("stale-task").lease_id == "new-lease"


def test_claim_still_blocks_live_owner_process(tmp_path: Path):
    import os

    store = _store(tmp_path)
    store.save(_lease(os.getpid(), seconds=3600.0, lease_id="live-lease"))

    with pytest.raises(CheckpointClaimError):
        store.claim(
            CheckpointRecord(task_id="stale-task", pending_step_ids=[]),
            owner_id="intruder",
            lease_id="intruder-lease",
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )

    assert store.load("stale-task").lease_id == "live-lease"


def test_recovery_reports_stale_lease_without_blocking_auto_recovery(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    repository = TaskRepository(events)
    task = repository.create("probe objective", task_id="stale-task")
    task = repository.transition(task.task_id, TaskStatus.ANALYZING, expected_version=task.version)
    task = repository.transition(task.task_id, TaskStatus.PLANNING, expected_version=task.version)
    task = repository.transition(task.task_id, TaskStatus.READY, expected_version=task.version)
    repository.transition(task.task_id, TaskStatus.RUNNING, expected_version=task.version)
    dead_pid = _dead_process_pid()
    checkpoints.save(
        CheckpointRecord(
            task_id="stale-task",
            pending_step_ids=["step"],
            active_step_id="step",
            active_step_repeatable=True,
            owner_id=f"pid-{dead_pid}-{uuid.uuid4().hex[:12]}",
            lease_id="dead-lease",
            lease_expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )

    report = RecoveryController(events, checkpoints).reconcile(dry_run=True)
    entry = next(item for item in report.tasks if item.task_id == "stale-task")

    kinds = {issue.kind.value for issue in entry.issues}
    assert "stale_lease" in kinds
    assert entry.status is TaskStatus.RUNNING
    assert entry.action.value == "restart_repeatable"
    assert entry.auto_recoverable is True
    assert not entry.requires_human_reconciliation
