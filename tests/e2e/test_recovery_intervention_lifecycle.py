"""Cross-subsystem e2e: recovery -> interventions -> operator decisions -> UI.

Extends the existing disk-backed lifecycle e2e with the newly integrated
subsystems: an interrupted task is surfaced through the API restart-recovery
route, imperfect autonomy outcomes become durable interventions, an operator
resolves them through the API with audit events, and the dashboard projections
(tool/permission/system views) reflect the same canonical state. Everything
runs disk-backed across a simulated restart.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.agent import AgentCore, ExecutionPlan, PlanStep
from app.api import ApiConfig, ApiRequest, LocalApiService
from app.autonomy import (
    DurableAutonomyQueue,
    InterventionStore,
    QueueJobStatus,
)
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import CheckpointRecord, CheckpointStore, TaskRepository, TaskStatus
from app.tools import build_readonly_registry
from app.ui.projection import dashboard, permission_view, system_view, tool_views


def _workspace(tmp_path: Path) -> dict:
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    return {
        "events": events,
        "checkpoints": checkpoints,
        "registry": registry,
        "queue": DurableAutonomyQueue(tmp_path / "autonomy-queue.jsonl"),
        "interventions": InterventionStore(tmp_path / "interventions.jsonl"),
        "tasks": TaskRepository(events),
    }


def _submit_running_task(ws: dict, task_id: str) -> None:
    core = AgentCore(ws["events"], ws["checkpoints"], ws["registry"], workspace_root=None)
    plan = ExecutionPlan(
        objective="e2e interrupted objective",
        metadata={"task_id": task_id},
        steps=[
            PlanStep(
                step_id="meta",
                tool_name="filesystem.file_metadata",
                arguments={"path": "."},
                repeatable=True,
            )
        ],
    )
    task = core.submit("e2e interrupted objective", task_id=task_id)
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
    claimed = ws["checkpoints"].claim(
        CheckpointRecord(task_id=task_id, pending_step_ids=["meta"]),
        owner_id="dead-worker",
        lease_id="dead-lease",
        lease_expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    ws["checkpoints"].save_owned(
        claimed.model_copy(update={"active_step_id": "meta", "active_step_repeatable": True}),
        owner_id="dead-worker",
        lease_id="dead-lease",
        lease_expires_at=datetime.now(UTC) + timedelta(hours=1),
    )


def _service(ws: dict, tmp_path: Path) -> LocalApiService:
    return LocalApiService(
        events=ws["events"],
        tasks=ws["tasks"],
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        config=ApiConfig(),
        checkpoints=ws["checkpoints"],
        autonomy_queue=ws["queue"],
        interventions=ws["interventions"],
        tools=ws["registry"],
    )


def test_interrupted_lifecycle_surfaces_recovery_interventions_and_views(tmp_path: Path):
    ws = _workspace(tmp_path)
    _submit_running_task(ws, "e2e-task")
    failed_job = ws["queue"].enqueue("e2e-task")
    ws["queue"].transition(failed_job.job_id, QueueJobStatus.FAILED, error="tool step failed")

    service = _service(ws, tmp_path)
    recovery = service.handle(
        ApiRequest(route="system.restart_recovery", payload={}, client_id="operator")
    )
    assert recovery.status_code == 200
    task_entry = next(item for item in recovery.body["tasks"] if item["task_id"] == "e2e-task")
    assert task_entry["action"] == "restart_repeatable"
    assert task_entry["auto_recoverable"] is True

    ws["interventions"].scan(ws["queue"])
    listed = service.handle(
        ApiRequest(route="autonomy.interventions.list", payload={}, client_id="operator")
    )
    assert listed.status_code == 200
    assert len(listed.body) == 1
    assert listed.body[0]["kind"] == "failed"

    resolved = service.handle(
        ApiRequest(
            route="autonomy.interventions.decide",
            payload={
                "intervention_id": listed.body[0]["intervention_id"],
                "operator": "amir",
                "note": "task requeued after recovery",
            },
            client_id="operator",
        )
    )
    assert resolved.status_code == 200
    assert resolved.body["status"] == "resolved"

    requeued = service.handle(
        ApiRequest(
            route="autonomy.requeue",
            payload={"job_id": failed_job.job_id},
            client_id="operator",
        )
    )
    assert requeued.status_code == 400, "only reconciled jobs may be requeued"

    # Simulated restart: a fresh service over the same durable state.
    ws_after = _workspace(tmp_path)
    service_after = _service(ws_after, tmp_path)
    recovery_after = service_after.handle(
        ApiRequest(route="system.restart_recovery", payload={}, client_id="operator")
    )
    assert recovery_after.status_code == 200
    assert any(
        event.event_type == "api.restart_recovery" for event in ws_after["events"].list_records()
    )
    interventions_after = service_after.handle(
        ApiRequest(route="autonomy.interventions.list", payload={}, client_id="operator")
    )
    assert interventions_after.status_code == 200
    assert interventions_after.body, "interventions are durable across restart"

    audit = [event.event_type for event in ws_after["events"].list_records()]
    assert "task.recovery_attempted" in audit
    assert "autonomy.intervention_decided" in audit


def test_dashboard_views_reflect_the_recovered_canonical_state(tmp_path: Path):
    ws = _workspace(tmp_path)
    _submit_running_task(ws, "e2e-task")
    service = _service(ws, tmp_path)
    service.handle(ApiRequest(route="system.restart_recovery", payload={}, client_id="operator"))

    events = EventStore(tmp_path / "events.jsonl")
    created_ids = [
        event.task_id
        for event in events.list_records()
        if event.event_type == "task.created" and event.task_id
    ]
    tasks = [ws["tasks"].get(task_id) for task_id in created_ids]
    config = ApiConfig()
    view = dashboard(
        tasks,
        [],
        [],
        locale="fa",
        tools=tool_views(ws["registry"]),
        permissions=permission_view(ws["registry"], config),
        system=system_view(
            events.stats(),
            memory_records=0,
            checkpoints=ws["checkpoints"],
            config=config,
        ),
    )

    assert view.system is not None
    assert view.system.event_records > 0
    assert view.system.checkpoint_count == 1
    assert view.system.health_label.fa == "سلامت"
    assert view.permissions is not None
    assert view.permissions.registry_read_only is True
    assert view.tools
    assert view.document.direction == "rtl"
    tasks = [card.task_id for card in view.tasks]
    assert "e2e-task" in tasks
