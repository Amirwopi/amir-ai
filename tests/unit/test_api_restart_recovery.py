"""Restart recovery and bounded-concurrency acceptance for the local API."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.agent import AgentCore, ExecutionPlan, PlanStep
from app.api import ApiConfig, ApiRequest, LocalApiService
from app.api.transport import ApiLifecycle, ConnectionGuard
from app.memory import MemoryStore
from app.persistence import EventStore
from app.recovery import RecoveryController
from app.research import ResearchStore
from app.tasks import CheckpointRecord, CheckpointStore, TaskRepository, TaskStatus
from app.tools import build_readonly_registry


def _service(tmp_path: Path, **overrides) -> LocalApiService:
    events = EventStore(tmp_path / "events.jsonl")
    memory = MemoryStore(tmp_path / "memory.jsonl")
    return LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=memory,
        research=ResearchStore(tmp_path / "research"),
        checkpoints=CheckpointStore(tmp_path / "checkpoints", events),
        **overrides,
    )


def _interrupted_task(tmp_path: Path) -> str:
    """Persist a task that looks exactly like one left by a crashed executor."""

    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path / "workspace")
    plan = ExecutionPlan(
        objective="restart recovery demo",
        metadata={"task_id": "restart-task"},
        steps=[
            PlanStep(
                step_id="meta",
                tool_name="filesystem.file_metadata",
                arguments={"path": "."},
                repeatable=True,
            )
        ],
    )
    task = core.submit("restart recovery demo", task_id="restart-task")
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
    core.repository.transition(task.task_id, TaskStatus.RUNNING, expected_version=task.version)
    claimed = checkpoints.claim(
        CheckpointRecord(task_id="restart-task", pending_step_ids=["meta"]),
        owner_id="dead-executor",
        lease_id="dead-lease",
        lease_expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    checkpoints.save_owned(
        claimed.model_copy(update={"active_step_id": "meta", "active_step_repeatable": True}),
        owner_id="dead-executor",
        lease_id="dead-lease",
        lease_expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    return "restart-task"


def test_restart_recovery_route_reconciles_and_audits(tmp_path: Path):
    task_id = _interrupted_task(tmp_path)
    service = _service(tmp_path)

    response = service.handle(
        ApiRequest(route="system.restart_recovery", payload={}, client_id="tester")
    )

    assert response.status_code == 200
    body = response.body
    assert body["task_count"] >= 1
    entry = next(item for item in body["tasks"] if item["task_id"] == task_id)
    assert entry["status"] == TaskStatus.RUNNING.value
    assert entry["action"] == "restart_repeatable"
    assert entry["auto_recoverable"] is True
    events = EventStore(tmp_path / "events.jsonl").list_records()
    assert any(event.event_type == "api.restart_recovery" for event in events)
    assert any(event.event_type == "task.recovery_attempted" for event in events)


def test_restart_recovery_without_checkpoints_fails_closed(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    service = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
    )

    response = service.handle(
        ApiRequest(route="system.restart_recovery", payload={}, client_id="tester")
    )

    assert response.status_code == 503
    assert response.body["error"] == "recovery_unavailable"


def test_controller_report_is_available_after_route_run(tmp_path: Path):
    task_id = _interrupted_task(tmp_path)
    service = _service(tmp_path)
    service.handle(ApiRequest(route="system.restart_recovery", payload={}, client_id="tester"))

    events = EventStore(tmp_path / "events.jsonl")
    report = RecoveryController(
        events, CheckpointStore(tmp_path / "checkpoints", events)
    ).reconcile(dry_run=True)
    entry = next(item for item in report.tasks if item.task_id == task_id)
    assert entry.status is TaskStatus.RUNNING
    assert entry.action.value == "restart_repeatable"


def test_connection_guard_bounds_admission():
    guard = ConnectionGuard(2)
    assert guard.acquire() is True
    assert guard.acquire() is True
    assert guard.acquire() is False, "admission must be refused once exhausted"
    guard.release()
    assert guard.acquire() is True
    with pytest.raises(ValueError):
        ConnectionGuard(0)


def _post_dispatch(host: str, port: int, route: str) -> tuple[int, bytes]:
    payload = json.dumps(
        {"request_id": "t-1", "route": route, "payload": {}, "client_id": "tester"}
    ).encode("utf-8")
    request = urllib.request.Request(
        f"http://{host}:{port}/v1/dispatch",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_transport_returns_503_while_all_connections_busy(tmp_path: Path):
    release = threading.Event()
    entered = threading.Event()
    results: list[int] = []

    def slow_diagnostics() -> dict:
        entered.set()
        release.wait(timeout=10)
        return {"slow": True}

    service = _service(
        tmp_path,
        config=ApiConfig(max_concurrent_connections=1),
        diagnostics_provider=slow_diagnostics,
    )
    lifecycle = ApiLifecycle(service)
    host, port = lifecycle.start()
    try:
        worker = threading.Thread(
            target=lambda: results.append(_post_dispatch(host, port, "diagnostics")[0])
        )
        worker.start()
        assert entered.wait(timeout=5), "slow request never started"

        try:
            with urllib.request.urlopen(f"http://{host}:{port}/healthz", timeout=10) as response:
                busy = response.status
        except urllib.error.HTTPError as exc:
            busy = exc.code
        assert busy == 503, "a second connection while saturated must receive 503"

        release.set()
        worker.join(timeout=10)
        assert results == [200]
    finally:
        release.set()
        lifecycle.stop()
