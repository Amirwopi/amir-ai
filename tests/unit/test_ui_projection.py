from datetime import UTC, datetime
from pathlib import Path

from app.memory import MemoryKind, MemoryProvenance, MemoryQuery, MemoryStore
from app.persistence import EventStore
from app.research import ResearchObjective, ResearchStore
from app.tasks import TaskRepository, TaskStatus
from app.ui import ChatMessageView, UiLocale, chat, dashboard, research_card


def test_dashboard_projects_actual_task_memory_research_state(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    tasks = TaskRepository(events)
    task = tasks.create("inspect workspace", task_id="task-1")
    task = tasks.transition(task.task_id, TaskStatus.ANALYZING, expected_version=task.version)
    memory = MemoryStore(tmp_path / "memory.jsonl")
    memory.upsert(
        "known fact",
        kind=MemoryKind.FACT,
        provenance=MemoryProvenance(source_type="test"),
    )
    research = ResearchStore(tmp_path / "research")
    objective = research.add_objective(ResearchObjective(question="What changed?"))

    view = dashboard(
        [task],
        memory.query(MemoryQuery()),
        [research_card(research, objective.objective_id)],
        locale=UiLocale.FA,
    )

    assert view.actual_state_only
    assert view.document.direction == "rtl"
    assert view.tasks[0].status == "analyzing"
    assert view.tasks[0].status_label.fa == "در حال تحلیل"
    assert view.memories[0].content == "known fact"
    assert view.research[0].source_count == 0


def test_chat_projection_does_not_invent_pending_or_streaming_state():
    message = ChatMessageView(
        role="assistant",
        content="READY",
        created_at=datetime.now(UTC),
    )
    view = chat([message], locale=UiLocale.EN)

    assert view.streaming is False
    assert view.messages[0].pending is False
    assert view.actual_state_only
