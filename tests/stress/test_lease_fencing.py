"""Cross-process lease-fencing acceptance for live tool calls and claim races.

The crash-injection suite proves what happens when a worker dies. This suite
proves what happens when a worker is still alive but has lost its lease: the
fenced primitives must reject every stale write, the executor must return a
typed ownership error without recording completion, and exactly one concurrent
claimer may win the initial claim race.
"""

from __future__ import annotations

import asyncio
import json
import multiprocessing
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from app.agent import AgentCore, ExecutionPlan, OwnershipLease, PlanStep
from app.persistence import EventStore
from app.tasks import (
    CheckpointClaimError,
    CheckpointRecord,
    CheckpointStore,
    TaskStatus,
)
from app.tools import ToolContract, ToolLimits, ToolRegistry, ToolRisk

LEASE_SECONDS = 0.8


class ProbeArguments(BaseModel):
    note: str = ""


class ProbeResult(BaseModel):
    ok: bool = True
    note: str = ""


def _probe_contract() -> ToolContract:
    return ToolContract(
        name="test.blocking_probe",
        version="1.0.0",
        description="read-only probe that blocks until released by the parent",
        args_model=ProbeArguments,
        result_model=ProbeResult,
        limits=ToolLimits(timeout_ms=30_000),
        risk=ToolRisk.READ_ONLY,
    )


class _ShortLease(OwnershipLease):
    """Lease whose fenced saves never extend beyond the short test window."""

    def refreshed(self, *, seconds: float = 60.0) -> OwnershipLease:
        return OwnershipLease(
            owner_id=self.owner_id,
            lease_id=self.lease_id,
            expires_at=datetime.now(UTC) + timedelta(seconds=LEASE_SECONDS),
        )


def _make_plan(task_id: str) -> ExecutionPlan:
    return ExecutionPlan(
        objective="blocking probe objective",
        metadata={"task_id": task_id},
        steps=[
            PlanStep(
                step_id="meta",
                tool_name="test.blocking_probe",
                arguments={"note": "lease-fencing"},
                repeatable=True,
            )
        ],
    )


def _ready_task(core: AgentCore, plan: ExecutionPlan, task_id: str) -> None:
    task = core.submit("blocking probe objective", task_id=task_id)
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


def _worker_with_live_tool(spec_path: str, release: multiprocessing.Event) -> None:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    events = EventStore(Path(spec["events"]))
    checkpoints = CheckpointStore(Path(spec["checkpoints"]), events)
    registry = ToolRegistry(events)
    started = multiprocessing.Event()

    def handler(arguments: ProbeArguments, context: Any) -> ProbeResult:
        started.set()
        release.wait(timeout=45)
        return ProbeResult(note=arguments.note)

    registry.register(_probe_contract(), handler)
    core = AgentCore(events, checkpoints, registry, workspace_root=spec["workspace"])
    plan = _make_plan(spec["task_id"])
    _ready_task(core, plan, spec["task_id"])
    result = asyncio.run(
        core.executor.execute(
            spec["task_id"],
            plan,
            ownership=_ShortLease(
                owner_id=spec["owner"],
                lease_id=spec["lease"],
                expires_at=datetime.now(UTC) + timedelta(seconds=LEASE_SECONDS),
            ),
        )
    )
    Path(spec["result"]).write_text(json.dumps(result.model_dump(mode="json")), encoding="utf-8")


def _wait_for_reclaim(
    checkpoints: CheckpointStore, *, owner: str, lease: str, timeout: float
) -> CheckpointRecord:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return checkpoints.claim(
                CheckpointRecord(task_id="lease-task", pending_step_ids=["meta"]),
                owner_id=owner,
                lease_id=lease,
                lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
            )
        except CheckpointClaimError as exc:  # the old lease is still inside its window
            last_error = exc
            time.sleep(0.05)
    raise AssertionError(f"lease reclaim never succeeded: {last_error}")


def test_stale_worker_loses_ownership_during_live_tool_call(tmp_path: Path):
    spec = {
        "events": str(tmp_path / "events.jsonl"),
        "checkpoints": str(tmp_path / "checkpoints"),
        "workspace": str(tmp_path / "workspace"),
        "result": str(tmp_path / "worker-a-result.json"),
        "task_id": "lease-task",
        "owner": "worker-a",
        "lease": "lease-a",
    }
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")

    release = multiprocessing.Event()
    worker = multiprocessing.Process(target=_worker_with_live_tool, args=(str(spec_path), release))
    worker.start()
    try:
        events = EventStore(tmp_path / "events.jsonl")
        checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not checkpoints.exists("lease-task"):
            time.sleep(0.02)
        reclaimed = _wait_for_reclaim(checkpoints, owner="worker-b", lease="lease-b", timeout=15)
        assert reclaimed.owner_id == "worker-b"
        current = checkpoints.load("lease-task")
        assert current.active_step_id == "meta", "canonical pending work is preserved"
        # The new owner proves fenced writes work for it by persisting usage.
        checkpoints.save_owned(
            current.model_copy(update={"budget_usage": {"steps_executed": 0}}),
            owner_id="worker-b",
            lease_id="lease-b",
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
        release.set()

        worker.join(timeout=60)
        assert not worker.is_alive(), "stale worker did not finish in time"
        assert worker.exitcode == 0

        result = json.loads((tmp_path / "worker-a-result.json").read_text(encoding="utf-8"))
        assert result["succeeded"] is False
        assert result["error"]["code"] == "ownership_error"
        assert result["status"] == TaskStatus.RUNNING.value

        stored = checkpoints.load("lease-task")
        assert stored.owner_id == "worker-b"
        assert stored.lease_id == "lease-b"
        assert "meta" in stored.pending_step_ids, "stale worker must not complete the step"
        event_types = [event.event_type for event in events.list_records()]
        assert "task.step_completed" not in event_types
        assert "task.step_failed" not in event_types
        assert "tool.invocation" in event_types, "the tool call itself did run and is audited"
        assert (
            AgentCore(
                events,
                checkpoints,
                ToolRegistry(events),
            )
            .repository.get("lease-task")
            .status
            is TaskStatus.RUNNING
        )
    finally:
        if worker.is_alive():
            worker.kill()
            worker.join(timeout=10)


def _race_claimer(spec_path: str, index: int, start: multiprocessing.Event) -> None:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    events = EventStore(Path(spec["events"]))
    checkpoints = CheckpointStore(Path(spec["checkpoints"]), events)
    start.wait(timeout=30)
    try:
        checkpoints.claim(
            CheckpointRecord(task_id="race-task", pending_step_ids=["step"]),
            owner_id=f"racer-{index}",
            lease_id=f"lease-{index}",
            lease_expires_at=datetime.now(UTC) + timedelta(seconds=30),
        )
        outcome = {"ok": True, "error": None}
    except CheckpointClaimError as exc:
        outcome = {"ok": False, "error": str(exc)}
    (Path(spec["results_dir"]) / f"result-{index}.json").write_text(
        json.dumps(outcome), encoding="utf-8"
    )


def test_concurrent_claims_elect_exactly_one_owner(tmp_path: Path):
    spec = {
        "events": str(tmp_path / "events.jsonl"),
        "checkpoints": str(tmp_path / "checkpoints"),
        "results_dir": str(tmp_path),
    }
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    start = multiprocessing.Event()
    racers = 6
    processes = [
        multiprocessing.Process(target=_race_claimer, args=(str(spec_path), index, start))
        for index in range(racers)
    ]
    for process in processes:
        process.start()
    start.set()
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0

    outcomes = [
        json.loads((tmp_path / f"result-{index}.json").read_text(encoding="utf-8"))
        for index in range(racers)
    ]
    winners = [outcome for outcome in outcomes if outcome["ok"]]
    losers = [outcome for outcome in outcomes if not outcome["ok"]]
    assert len(winners) == 1, f"expected exactly one claim winner, got {len(winners)}"
    assert len(losers) == racers - 1
    assert all("owned by another active executor" in item["error"] for item in losers)

    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    stored = checkpoints.load("race-task")
    winner_index = outcomes.index(winners[0])
    assert stored.owner_id == f"racer-{winner_index}"
    checkpoint_events = [
        event for event in events.list_records() if event.event_type == "task.checkpoint_recorded"
    ]
    assert len(checkpoint_events) == 1, "the race must persist exactly one canonical claim"


def _claim_then_save(spec_path: str) -> None:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    events = EventStore(Path(spec["events"]))
    checkpoints = CheckpointStore(Path(spec["checkpoints"]), events)
    checkpoints.claim(
        CheckpointRecord(task_id="fenced-task", pending_step_ids=["step"]),
        owner_id="owner-a",
        lease_id="lease-a",
        lease_expires_at=datetime.now(UTC) + timedelta(seconds=30),
    )
    checkpoints.save_owned(
        checkpoints.load("fenced-task").model_copy(
            update={"last_completed_step_id": "step", "pending_step_ids": []}
        ),
        owner_id="owner-a",
        lease_id="lease-a",
        lease_expires_at=datetime.now(UTC) + timedelta(seconds=30),
    )


def test_fenced_writes_reject_the_losing_process_across_processes(tmp_path: Path):
    spec = {
        "events": str(tmp_path / "events.jsonl"),
        "checkpoints": str(tmp_path / "checkpoints"),
    }
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")

    child = multiprocessing.Process(target=_claim_then_save, args=(str(spec_path),))
    child.start()
    child.join(timeout=30)
    assert child.exitcode == 0

    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    before_events = len(events.list_records())

    with pytest.raises(CheckpointClaimError):
        checkpoints.save_owned(
            checkpoints.load("fenced-task").model_copy(update={"pending_step_ids": ["hijack"]}),
            owner_id="owner-b",
            lease_id="lease-b",
            lease_expires_at=datetime.now(UTC) + timedelta(seconds=30),
        )

    stored = checkpoints.load("fenced-task")
    assert stored.pending_step_ids == []
    assert stored.owner_id == "owner-a"
    assert len(events.list_records()) == before_events, "a rejected save must not emit events"
