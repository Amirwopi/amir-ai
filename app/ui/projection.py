"""Pure projections from canonical domain state to UI view models."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from app.memory import MemoryHit
from app.research import ResearchStore
from app.tasks import Task
from app.tools import READ_ONLY_PERMISSIONS

from .models import (
    ChatMessageView,
    ChatView,
    DashboardView,
    MemoryCard,
    PermissionView,
    ResearchCard,
    SystemView,
    TaskCard,
    ToolView,
    UiDocument,
    UiLocale,
    UiText,
)

if TYPE_CHECKING:
    from app.api import ApiConfig
    from app.persistence import StoreStats
    from app.tasks import CheckpointStore
    from app.tools import ToolRegistry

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
        session_id=task.session_id,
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


def tool_views(registry: ToolRegistry | None) -> tuple[ToolView, ...]:
    """Project every registered tool contract; read-only registry enforced upstream."""

    if registry is None:
        return ()
    return tuple(
        ToolView(
            name=descriptor.name,
            version=descriptor.version,
            description=descriptor.description,
            risk=descriptor.risk.value,
            permissions=tuple(permission.value for permission in descriptor.permissions),
            requires_approval=descriptor.requires_approval,
            timeout_ms=descriptor.limits.timeout_ms,
        )
        for descriptor in registry.list_tools()
    )


def permission_view(registry: ToolRegistry | None, config: ApiConfig) -> PermissionView:
    """Project the enforced permission posture from actual registration state."""

    descriptors = registry.list_tools() if registry is not None else []
    gated = tuple(descriptor.name for descriptor in descriptors if descriptor.requires_approval)
    # An absent registry proves nothing; the posture claim stays false so the
    # view never overstates what is enforced.
    read_only = registry is not None and all(
        set(descriptor.permissions) <= READ_ONLY_PERMISSIONS for descriptor in descriptors
    )
    return PermissionView(
        registry_read_only=read_only,
        read_only_permissions=tuple(
            sorted(permission.value for permission in READ_ONLY_PERMISSIONS)
        ),
        approval_gated_tools=gated,
        api_loopback_only=True,
        api_bearer_auth_enabled=config.bearer_token is not None,
        api_rate_limit=config.requests_per_window,
        labels=(
            UiText(en="Read-only tools enforced", fa="ابزارهای فقط‌خواندنی اعمال می‌شوند"),
            UiText(en="Fail-closed approvals", fa="تأییدها fail-closed هستند"),
        ),
    )


def system_view(
    events_stats: StoreStats,
    memory_records: int,
    checkpoints: CheckpointStore | None,
    config: ApiConfig,
) -> SystemView:
    """Project bounded health statistics from the canonical stores."""

    checkpoint_count = 0
    if checkpoints is not None and checkpoints.directory.is_dir():
        checkpoint_count = len(
            [path for path in checkpoints.directory.glob("*.json") if path.is_file()]
        )
    healthy = events_stats.corrupt_records == 0 and not events_stats.truncated_tail
    return SystemView(
        api_host=config.host,
        event_records=events_stats.records,
        event_corrupt_records=events_stats.corrupt_records,
        event_truncated_tail=events_stats.truncated_tail,
        memory_records=memory_records,
        checkpoint_count=checkpoint_count,
        health_label=UiText(en="Healthy", fa="سلامت")
        if healthy
        else UiText(en="Degraded", fa="ناسالم"),
    )


def dashboard(
    tasks: Iterable[Task],
    memories: Iterable[MemoryHit],
    research: Iterable[ResearchCard],
    *,
    locale: str = UiLocale.EN,
    tools: tuple[ToolView, ...] | None = None,
    permissions: PermissionView | None = None,
    system: SystemView | None = None,
) -> DashboardView:
    return DashboardView(
        document=document(locale),
        tasks=tuple(task_card(task) for task in tasks),
        memories=tuple(memory_card(hit) for hit in memories),
        research=tuple(research),
        tools=tools or (),
        permissions=permissions,
        system=system,
    )


def chat(
    messages: Iterable[ChatMessageView], *, locale: str = UiLocale.EN, streaming: bool = False
) -> ChatView:
    return ChatView(document=document(locale), messages=tuple(messages), streaming=streaming)
