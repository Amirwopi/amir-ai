"""Pure projections from canonical domain state to UI view models."""

from __future__ import annotations

from collections.abc import Iterable

from app.memory import MemoryHit
from app.research import ResearchStore
from app.tasks import Task

from .models import (
    ChatMessageView,
    ChatView,
    DashboardView,
    MemoryCard,
    ResearchCard,
    TaskCard,
    UiDocument,
    UiLocale,
    UiText,
)

_STATUS_LABELS = {
    "created": UiText(en="Created", fa="ایجادشده"),
    "analyzing": UiText(en="Analyzing", fa="در حال تحلیل"),
    "planning": UiText(en="Planning", fa="در حال برنامه‌ریزی"),
    "running": UiText(en="Running", fa="در حال اجرا"),
    "completed": UiText(en="Completed", fa="تکمیل‌شده"),
    "failed": UiText(en="Failed", fa="ناموفق"),
    "cancelled": UiText(en="Cancelled", fa="لغوشده"),
}


def document(locale: str = UiLocale.EN, *, title: UiText | None = None) -> UiDocument:
    normalized = UiLocale.FA if locale == UiLocale.FA else UiLocale.EN
    return UiDocument(
        locale=normalized,
        direction="rtl" if normalized == UiLocale.FA else "ltr",
        title=title or UiText(en="Amir AI", fa="امیر ای‌آی"),
    )


def task_card(task: Task) -> TaskCard:
    return TaskCard(
        task_id=task.task_id,
        objective=task.user_objective,
        status=task.status.value,
        status_label=_STATUS_LABELS.get(
            task.status.value,
            UiText(en=task.status.value, fa=task.status.value),
        ),
        updated_at=task.updated_at,
        error=task.error.message if task.error else None,
    )


def memory_card(hit: MemoryHit) -> MemoryCard:
    return MemoryCard(
        memory_id=hit.memory.memory_id,
        kind=hit.memory.kind.value,
        content=hit.memory.content,
        score=hit.score,
        attribution=hit.attribution,
    )


def research_card(store: ResearchStore, objective_id: str) -> ResearchCard:
    objective = store.objective(objective_id)
    return ResearchCard(
        objective_id=objective.objective_id,
        question=objective.question,
        source_count=len(store.sources(objective_id)),
        evidence_count=len(store.evidence(objective_id)),
        citation_count=len(store.citations(objective_id)),
    )


def dashboard(
    tasks: Iterable[Task],
    memories: Iterable[MemoryHit],
    research: Iterable[ResearchCard],
    *,
    locale: str = UiLocale.EN,
) -> DashboardView:
    return DashboardView(
        document=document(locale),
        tasks=tuple(task_card(task) for task in tasks),
        memories=tuple(memory_card(hit) for hit in memories),
        research=tuple(research),
    )


def chat(
    messages: Iterable[ChatMessageView], *, locale: str = UiLocale.EN, streaming: bool = False
) -> ChatView:
    return ChatView(document=document(locale), messages=tuple(messages), streaming=streaming)
