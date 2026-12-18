"""Dashboard listing and system-status routes over canonical stores (Phase 11)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.api import LocalApiService, TaskListRequest
from app.autonomy import DurableAutonomyQueue, InterventionStore
from app.autonomy.queue import QueueJobStatus
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import (
    ResearchCitation,
    ResearchEvidence,
    ResearchObjective,
    ResearchRun,
    ResearchSource,
    ResearchStore,
)
from app.tasks import TaskRepository
from app.tools import build_readonly_registry


class _Pause:
    def __init__(self) -> None:
        self.active = False

    def __call__(self) -> bool:
        return self.active


def _service(root: Path, **overrides) -> LocalApiService:
    events = EventStore(root / "events.jsonl")
    kwargs = dict(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(root / "memory.jsonl"),
        research=ResearchStore(root / "research"),
        tools=build_readonly_registry(events, [root]),
    )
    kwargs.update(overrides)
    return LocalApiService(**kwargs)


def test_tasks_list_is_bounded_newest_first_and_session_aware(tmp_path: Path):
    service = _service(tmp_path)
    first = service.tasks.create("oldest objective", task_id="task-1", session_id="session-1")
    service.tasks.create("middle objective", task_id="task-2")
    service.tasks.create("newest objective", task_id="task-3")

    listed = service._list_tasks({"limit": 2})

    assert [task["task_id"] for task in listed] == ["task-3", "task-2"]
    assert listed[0]["session_id"] is None
    full = service._list_tasks({"limit": 10})
    assert [task["task_id"] for task in full] == ["task-3", "task-2", "task-1"]
    assert full[2]["session_id"] == "session-1"
    assert full[2]["status"] == "created"
    assert first.session_id == "session-1"


def test_tasks_list_rejects_invalid_limits(tmp_path: Path):
    service = _service(tmp_path)
    with pytest.raises(ValidationError):
        TaskListRequest(limit=0)
    with pytest.raises(ValidationError):
        TaskListRequest(limit=501)
    with pytest.raises(ValueError):
        service.tasks.list(limit=0)


def test_task_session_id_survives_history_projection(tmp_path: Path):
    service = _service(tmp_path)
    service.tasks.create("objective", task_id="task-1", session_id="session-9")

    projected = service.tasks.get("task-1")

    assert projected.session_id == "session-9"


def test_research_listing_and_detail_reflect_canonical_records(tmp_path: Path):
    service = _service(tmp_path)
    objective = service.research.add_objective(ResearchObjective(question="what?"))
    source = service.research.add_source(
        ResearchSource(
            objective_id=objective.objective_id,
            uri="https://example.test/page",
            title="Example",
            adapter="web",
        )
    )
    evidence = service.research.add_evidence(
        ResearchEvidence(
            objective_id=objective.objective_id, source_id=source.source_id, quote="evidence text"
        )
    )
    service.research.add_citation(
        ResearchCitation(
            objective_id=objective.objective_id, evidence_id=evidence.evidence_id, label="[1]"
        )
    )
    service.research.add_run(ResearchRun(objective_id=objective.objective_id))

    cards = service._list_research_objectives({"limit": 10})

    assert len(cards) == 1
    assert cards[0]["objective_id"] == objective.objective_id
    assert cards[0]["source_count"] == 1
    assert cards[0]["evidence_count"] == 1
    assert cards[0]["citation_count"] == 1

    detail = service._research_objective_detail({"objective_id": objective.objective_id})

    assert detail["objective"]["question"] == "what?"
    assert detail["sources"][0]["uri"].startswith("https://")
    assert detail["evidence"][0]["quote"] == "evidence text"
    assert detail["citations"][0]["label"] == "[1]"
    assert detail["runs"][0]["status"] == "draft"


def test_research_detail_rejects_unknown_objectives(tmp_path: Path):
    service = _service(tmp_path)
    try:
        service._research_objective_detail({"objective_id": "missing"})
    except KeyError:
        pass
    else:
        raise AssertionError("unknown objective must fail")


def test_system_status_composes_real_state_and_honest_unavailability(tmp_path: Path):
    pause = _Pause()
    queue = DurableAutonomyQueue(tmp_path / "queue.jsonl")
    interventions = InterventionStore(tmp_path / "interventions.jsonl")
    service = _service(
        tmp_path,
        autonomy_queue=queue,
        interventions=interventions,
        pause_provider=pause,
    )
    service.tasks.create("objective", task_id="task-1")
    job = queue.enqueue("task-1")
    queue.transition(job.job_id, QueueJobStatus.REQUIRES_RECONCILIATION, error="stale worker")
    interventions.scan(queue)

    status = service._system_status({})

    assert status["system"]["event_records"] >= 1
    assert status["system"]["health_label"]["en"] in {"Healthy", "Degraded"}
    assert status["permissions"]["registry_read_only"] is True
    assert status["permissions"]["api_loopback_only"] is True
    assert status["availability"]["tools"] is True
    assert status["availability"]["stream"] is False
    assert status["availability"]["models"] is False
    assert status["availability"]["pause"] is True
    assert status["pause"] == {"available": True, "paused": False}
    assert status["models"] == []
    assert status["autonomy"]["queue"]["status_counts"] == {"requires_reconciliation": 1}
    assert status["autonomy"]["interventions"]["open"] == 1

    pause.active = True
    assert service._system_status({})["pause"]["paused"] is True

    bare = _service(tmp_path / "bare")
    bare_status = bare._system_status({})
    assert bare_status["pause"] == {"available": False, "paused": None}
    assert bare_status["autonomy"] == {"queue": None, "interventions": None}
    assert bare_status["availability"]["autonomy_queue"] is False
    assert bare_status["availability"]["interventions"] is False


def test_system_status_rejects_payloads(tmp_path: Path):
    service = _service(tmp_path)
    try:
        service._system_status({"unexpected": True})
    except ValueError:
        pass
    else:
        raise AssertionError("system.status must not accept payloads")
