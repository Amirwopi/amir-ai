"""Partial-result intervention and approved-replan execution acceptance."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.agent import AgentCore, ExecutionPlan, PlanStep
from app.autonomy import (
    DurableAutonomyQueue,
    InterventionKind,
    InterventionStatus,
    InterventionStore,
    QueueJobStatus,
    ReplanBudgetError,
    ReplanExecutor,
    ReplanStore,
)
from app.persistence import EventStore
from app.tasks import CheckpointStore, TaskStatus
from app.tools import build_readonly_registry


def _queue(tmp_path: Path) -> DurableAutonomyQueue:
    return DurableAutonomyQueue(tmp_path / "autonomy-queue.jsonl")


def test_scan_opens_interventions_for_imperfect_outcomes(tmp_path: Path):
    queue = _queue(tmp_path)
    failed = queue.enqueue("task-a")
    partial = queue.enqueue("task-b")
    ok = queue.enqueue("task-c")
    queue.enqueue("task-d")
    queue.transition(failed.job_id, QueueJobStatus.FAILED, error="tool step failed")
    queue.transition(partial.job_id, QueueJobStatus.COMPLETED, result={"partial_result": True})
    queue.transition(ok.job_id, QueueJobStatus.COMPLETED, result={"ok": True})
    store = InterventionStore(tmp_path / "interventions.jsonl")

    created = store.scan(queue)

    kinds = {(item.task_id, item.kind) for item in created}
    assert ("task-a", InterventionKind.FAILED) in kinds
    assert ("task-b", InterventionKind.PARTIAL_RESULT) in kinds
    assert ("task-c", InterventionKind.PARTIAL_RESULT) not in kinds
    assert all(item.task_id != "task-d" for item in created), "queued jobs are not interventions"

    again = store.scan(queue)
    assert again == [], "scanning is idempotent per job"


def test_reconciliation_and_expiry_surface_as_interventions(tmp_path: Path):
    queue = _queue(tmp_path)
    expired = queue.enqueue("task-e")
    queue.transition(expired.job_id, QueueJobStatus.EXPIRED, error="deadline missed")
    store = InterventionStore(tmp_path / "interventions.jsonl")

    created = store.scan(queue)

    assert created[0].kind is InterventionKind.EXPIRED
    assert created[0].reason == "deadline missed"


def test_acknowledge_and_resolve_require_named_operators(tmp_path: Path):
    queue = _queue(tmp_path)
    job = queue.enqueue("task-f")
    queue.transition(job.job_id, QueueJobStatus.FAILED, error="boom")
    store = InterventionStore(tmp_path / "interventions.jsonl")
    record = store.scan(queue)[0]

    with pytest.raises(ValueError):
        store.resolve(record.intervention_id, operator="  ")

    acknowledged = store.acknowledge(record.intervention_id, operator="amir", note="looking")
    assert acknowledged.status is InterventionStatus.ACKNOWLEDGED
    resolved = store.resolve(record.intervention_id, operator="amir", note="requeued manually")
    assert resolved.status is InterventionStatus.RESOLVED

    with pytest.raises(ValueError):
        store.resolve(record.intervention_id, operator="amir")


def test_intervention_routes_through_the_local_api(tmp_path: Path):
    from app.api import ApiRequest, LocalApiService
    from app.memory import MemoryStore
    from app.research import ResearchStore
    from app.tasks import TaskRepository

    events = EventStore(tmp_path / "events.jsonl")
    queue = DurableAutonomyQueue(tmp_path / "autonomy-queue.jsonl")
    job = queue.enqueue("task-g")
    queue.transition(job.job_id, QueueJobStatus.REQUIRES_RECONCILIATION, error="restart")
    interventions = InterventionStore(tmp_path / "interventions.jsonl")
    interventions.scan(queue)
    service = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        autonomy_queue=queue,
        interventions=interventions,
    )

    listed = service.handle(
        ApiRequest(route="autonomy.interventions.list", payload={}, client_id="tester")
    )
    assert listed.status_code == 200
    assert len(listed.body) == 1
    intervention_id = listed.body[0]["intervention_id"]

    decided = service.handle(
        ApiRequest(
            route="autonomy.interventions.decide",
            payload={"intervention_id": intervention_id, "operator": "amir", "note": "done"},
            client_id="tester",
        )
    )
    assert decided.status_code == 200
    assert decided.body["status"] == "resolved"
    assert any(
        event.event_type == "autonomy.intervention_decided" for event in events.list_records()
    )

    unavailable = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
    )
    missing = unavailable.handle(
        ApiRequest(route="autonomy.interventions.list", payload={}, client_id="tester")
    )
    assert missing.status_code == 503


def _plan(task_id: str, *, note: str = "replan") -> ExecutionPlan:
    return ExecutionPlan(
        objective="replanned objective",
        metadata={"task_id": task_id},
        steps=[
            PlanStep(step_id="meta", tool_name="filesystem.file_metadata", arguments={"path": "."})
        ],
    )


def _core(tmp_path: Path) -> AgentCore:
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    return AgentCore(events, checkpoints, registry, workspace_root=tmp_path)


@pytest.mark.anyio
async def test_approved_replan_executes_exactly_once_through_the_runtime(tmp_path: Path):
    store = ReplanStore(tmp_path / "replans.jsonl")
    events = EventStore(tmp_path / "events.jsonl")
    core = _core(tmp_path)
    task = core.submit("replanned objective", task_id="replan-task")
    plan = _plan(task.task_id)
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
    proposal = store.propose(
        task_id=task.task_id,
        parent_plan_id=plan.plan_id,
        reason="step failed with verification error",
        evidence_ids=("evidence-1",),
        proposed_plan=plan.model_dump(mode="json"),
    )

    async def runner(task_id: str, candidate: ExecutionPlan) -> dict:
        return (await core.run(task_id, candidate, approval_granted=True)).model_dump(mode="json")

    executor = ReplanExecutor(store, events, tmp_path / "replan-executions.jsonl", runner=runner)

    with pytest.raises(ValueError, match="proposed, not approved"):
        await executor.execute_approved(proposal.proposal_id, executor_identity="amir")
    assert executor.executions() == []

    store.decide(proposal.proposal_id, approved=True)
    executed = await executor.execute_approved(proposal.proposal_id, executor_identity="amir")

    assert executed.status.value == "succeeded"
    assert executed.result["succeeded"] is True
    assert executed.result["status"] == TaskStatus.COMPLETED.value

    replayed = await executor.execute_approved(proposal.proposal_id, executor_identity="amir")
    assert replayed.record_id == executed.record_id, "approval executes exactly once"
    assert len(executor.executions()) == 1
    assert any(event.event_type == "autonomy.replan_executed" for event in events.list_records())

    with pytest.raises(ReplanBudgetError):
        second = store.propose(
            task_id=task.task_id,
            parent_plan_id=plan.plan_id,
            reason="second attempt",
            evidence_ids=("evidence-2",),
            proposed_plan=plan.model_dump(mode="json"),
        )
        store.decide(second.proposal_id, approved=True)
        await executor.execute_approved(second.proposal_id, executor_identity="amir")


@pytest.mark.anyio
async def test_invalid_or_failing_replans_are_recorded_fail_closed(tmp_path: Path):
    store = ReplanStore(tmp_path / "replans.jsonl")
    events = EventStore(tmp_path / "events.jsonl")
    executor = ReplanExecutor(
        store,
        events,
        tmp_path / "replan-executions.jsonl",
        runner=lambda task_id, plan: (_ for _ in ()).throw(RuntimeError("runner exploded")),
    )
    proposal = store.propose(
        task_id="task-x",
        parent_plan_id="plan-1",
        reason="regression detected",
        evidence_ids=("evidence-1",),
        proposed_plan={"not": "a plan"},
    )
    store.decide(proposal.proposal_id, approved=True)

    executed = await executor.execute_approved(proposal.proposal_id, executor_identity="amir")

    assert executed.status.value == "failed"
    assert "invalid proposed plan" in (executed.error or "")

    failing = store.propose(
        task_id="task-y",
        parent_plan_id="plan-2",
        reason="regression detected",
        evidence_ids=("evidence-2",),
        proposed_plan=ExecutionPlan(
            objective="valid plan",
            steps=[
                PlanStep(
                    step_id="meta", tool_name="filesystem.file_metadata", arguments={"path": "."}
                )
            ],
        ).model_dump(mode="json"),
    )
    store.decide(failing.proposal_id, approved=True)
    failed = await executor.execute_approved(failing.proposal_id, executor_identity="amir")
    assert failed.status.value == "failed"
    assert "runner exploded" in (failed.error or "")
    assert (
        len(
            [
                event
                for event in events.list_records()
                if event.event_type == "autonomy.replan_executed"
            ]
        )
        == 2
    )
