"""Tool, permission, and system dashboard view acceptance (Phase 11)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app.api import ApiConfig
from app.memory import (
    MemoryAction,
    MemoryEvent,
    MemoryHit,
    MemoryKind,
    MemoryProvenance,
    PrivacyClass,
)
from app.persistence import EventStore
from app.tasks import CheckpointRecord, CheckpointStore
from app.tools import build_readonly_registry
from app.ui.projection import dashboard, permission_view, system_view, tool_views


def _hit(content: str) -> MemoryHit:
    return MemoryHit(
        memory=MemoryEvent(
            action=MemoryAction.UPSERT,
            kind=MemoryKind.FACT,
            content=content,
            provenance=MemoryProvenance(source_type="test"),
            privacy=PrivacyClass.PRIVATE,
            created_at=datetime.now(UTC),
        ),
        score=0.9,
        attribution=("embedding",),
    )


def test_tool_views_project_registered_contracts(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [tmp_path])

    views = tool_views(registry)

    assert views, "the read-only filesystem tools must be visible"
    assert all(view.risk == "read_only" for view in views)
    assert all(not view.requires_approval for view in views)
    assert all(view.timeout_ms >= 1 for view in views)
    assert any(view.name == "filesystem.file_metadata" for view in views)
    assert tool_views(None) == ()


def test_permission_view_reflects_actual_enforcement(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [tmp_path])
    config = ApiConfig(bearer_token="secret", requests_per_window=42)

    view = permission_view(registry, config)

    assert view.registry_read_only is True
    assert "filesystem.read" in view.read_only_permissions
    assert view.approval_gated_tools == ()
    assert view.api_loopback_only is True
    assert view.api_bearer_auth_enabled is True
    assert view.api_rate_limit == 42
    assert view.labels, "bilingual posture labels are part of the view"
    assert all(label.fa for label in view.labels)


def test_permission_view_never_overstates_without_registry(tmp_path: Path):
    view = permission_view(None, ApiConfig())

    assert view.registry_read_only is False, "an absent registry proves nothing"


def test_system_view_projects_bounded_store_health(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    events.append_event(event_type="test.record", payload={"index": 1})
    events.append_event(event_type="test.record", payload={"index": 2})
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    checkpoints.save(CheckpointRecord(task_id="demo-task", pending_step_ids=["step"]))
    config = ApiConfig()

    view = system_view(events.stats(), memory_records=7, checkpoints=checkpoints, config=config)

    # Two test records plus the canonical checkpoint event written by save().
    assert view.event_records == 3
    assert view.event_corrupt_records == 0
    assert view.event_truncated_tail is False
    assert view.memory_records == 7
    assert view.checkpoint_count == 1
    assert view.api_host == "127.0.0.1"
    assert view.health_label.fa == "سلامت"


def test_system_view_flags_corrupted_store_as_degraded(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    events.append_event(event_type="test.record", payload={"index": 1})
    with (tmp_path / "events.jsonl").open("a", encoding="utf-8") as stream:
        stream.write('{"event_id": "broken", "event_type": "test.record"\n')

    stats = EventStore(tmp_path / "events.jsonl").stats()
    view = system_view(stats, memory_records=0, checkpoints=None, config=ApiConfig())

    assert stats.corrupt_records == 1
    assert stats.truncated_tail is False
    assert view.health_label.en == "Degraded"
    assert view.health_label.fa == "ناسالم"


def test_dashboard_includes_the_new_views_without_breaking_old_callers(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    registry = build_readonly_registry(events, [tmp_path])
    config = ApiConfig()

    view = dashboard(
        [],
        [_hit("demo memory")],
        [],
        locale="fa",
        tools=tool_views(registry),
        permissions=permission_view(registry, config),
        system=system_view(events.stats(), 0, None, config),
    )

    assert view.document.direction == "rtl"
    assert view.tools
    assert view.permissions is not None
    assert view.permissions.registry_read_only is True
    assert view.system is not None
    assert view.actual_state_only is True

    legacy = dashboard([], [], [])
    assert legacy.tools == ()
    assert legacy.permissions is None
    assert legacy.system is None
