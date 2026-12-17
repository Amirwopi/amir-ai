from pathlib import Path

from app.api import ApiConfig, ApiRequest, LocalApiService
from app.memory import MemoryKind, MemoryProvenance, MemoryQuery, MemoryStore, PrivacyClass
from app.persistence import EventStore
from app.research import (
    ContentTrust,
    ResearchCitation,
    ResearchEvidence,
    ResearchObjective,
    ResearchRun,
    ResearchSource,
    ResearchStatus,
    ResearchStore,
    SourceTrust,
)
from app.tasks import TaskRepository, TaskStatus
from app.ui import UiSessionStore


def _service(root: Path):
    events = EventStore(root / "events.jsonl")
    memory = MemoryStore(root / "memory.jsonl")
    research = ResearchStore(root / "research")
    tasks = TaskRepository(events)
    return (
        events,
        memory,
        research,
        tasks,
        LocalApiService(
            events=events,
            tasks=tasks,
            memory=memory,
            research=research,
            config=ApiConfig(bearer_token="test-token"),
        ),
    )


def _dispatch(service: LocalApiService, route: str, payload: dict):
    response = service.handle(
        ApiRequest(route=route, payload=payload, bearer_token="test-token", client_id="e2e")
    )
    assert response.status_code == 200, response.body
    return response.body


def test_disk_backed_subsystems_reconstruct_one_linked_lifecycle(tmp_path: Path):
    events, memory, research, tasks, service = _service(tmp_path)
    session_id = "session-e2e"
    task_id = "task-e2e"

    task = tasks.create(
        "collect and verify a local research note",
        success_criteria=("research is cited", "task is verified"),
        task_id=task_id,
        session_id=session_id,
    )
    for status in (
        TaskStatus.ANALYZING,
        TaskStatus.PLANNING,
        TaskStatus.READY,
        TaskStatus.RUNNING,
        TaskStatus.VERIFYING,
        TaskStatus.COMPLETED,
    ):
        task = tasks.transition(task.task_id, status, expected_version=task.version)

    memory_event = memory.upsert(
        "verified local research note",
        kind=MemoryKind.EPISODIC,
        provenance=MemoryProvenance(
            source_type="task",
            source_id=task_id,
            verified=True,
        ),
        session_id=session_id,
        metadata={"task_id": task_id},
    )
    sensitive_memory = memory.upsert(
        "private diagnostic detail",
        kind=MemoryKind.FACT,
        provenance=MemoryProvenance(source_type="task", source_id=task_id),
        privacy=PrivacyClass.SENSITIVE,
        session_id=session_id,
    )

    objective = research.add_objective(
        ResearchObjective(objective_id="objective-e2e", question="What was verified?")
    )
    source = research.add_source(
        ResearchSource(
            source_id="source-e2e",
            objective_id=objective.objective_id,
            uri="https://example.test/note",
            title="Local note",
            adapter="fixture",
            trust=SourceTrust.HIGH,
            content_trust=ContentTrust.REVIEWED,
            content_bytes=32,
        )
    )
    evidence = research.add_evidence(
        ResearchEvidence(
            evidence_id="evidence-e2e",
            objective_id=objective.objective_id,
            source_id=source.source_id,
            quote="The task was verified.",
            content_trust=ContentTrust.REVIEWED,
        )
    )
    citation = research.add_citation(
        ResearchCitation(
            citation_id="citation-e2e",
            objective_id=objective.objective_id,
            evidence_id=evidence.evidence_id,
            label="note:verified",
        )
    )
    run = research.add_run(
        ResearchRun(
            run_id="run-e2e",
            objective_id=objective.objective_id,
            status=ResearchStatus.COMPLETE,
            source_ids=(source.source_id,),
            evidence_ids=(evidence.evidence_id,),
            citation_ids=(citation.citation_id,),
        )
    )

    sessions = UiSessionStore(tmp_path / "sessions.jsonl")
    session = sessions.create("Linked lifecycle", session_id=session_id)
    session = sessions.append_message(
        session.session_id,
        "user",
        "collect the note",
        task_id=task_id,
    )
    sessions.append_message(
        session.session_id,
        "system",
        "private diagnostic detail",
        task_id=task_id,
        privacy=PrivacyClass.SENSITIVE,
    )

    task_response = _dispatch(service, "tasks.get", {"task_id": task_id})
    memory_response = _dispatch(
        service,
        "memory.query",
        {"session_id": session_id, "exact_content": memory_event.content},
    )
    research_response = _dispatch(
        service,
        "research.objective.create",
        {"question": "A second objective is rejected by no implicit side effects"},
    )

    assert task_response["status"] == TaskStatus.COMPLETED.value
    assert memory_response[0]["memory"]["record_id"] == memory_event.record_id
    assert research_response["question"].startswith("A second objective")
    assert run.run_id == "run-e2e"
    assert sensitive_memory.memory_id not in {
        hit.memory.memory_id for hit in memory.query(MemoryQuery(session_id=session_id))
    }
    assert [message.content for message in session.messages] == ["collect the note"]
    assert session.task_ids == (task_id,)
    assert len(list(events.for_task(task_id))) == task.version

    restarted_events, restarted_memory, restarted_research, restarted_tasks, restarted_service = (
        _service(tmp_path)
    )
    restarted_sessions = UiSessionStore(tmp_path / "sessions.jsonl")

    reconstructed_task = restarted_tasks.get(task_id)
    reconstructed_session = restarted_sessions.get(session_id)
    reconstructed_memory = restarted_memory.query(
        MemoryQuery(session_id=session_id, exact_content=memory_event.content)
    )
    reconstructed_objective = restarted_research.objective(objective.objective_id)
    history = list(restarted_events.for_task(task_id))

    assert reconstructed_task.status is TaskStatus.COMPLETED
    assert reconstructed_task.version == task.version
    assert reconstructed_session.task_ids == (task_id,)
    assert [message.content for message in reconstructed_session.messages] == ["collect the note"]
    assert len(reconstructed_memory) == 1
    assert reconstructed_memory[0].memory.memory_id == memory_event.memory_id
    assert reconstructed_objective.question == objective.question
    assert len(restarted_research.sources(objective.objective_id)) == 1
    assert len(restarted_research.evidence(objective.objective_id)) == 1
    assert len(restarted_research.citations(objective.objective_id)) == 1
    assert len(restarted_research.runs(objective.objective_id)) == 1
    assert len(history) == reconstructed_task.version
    assert (
        restarted_service.handle(
            ApiRequest(route="tasks.get", payload={"task_id": task_id}, bearer_token="wrong")
        ).status_code
        == 401
    )
