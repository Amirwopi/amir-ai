"""Durable session rename/reopen semantics (Phase 11)."""

from pathlib import Path

import pytest

from app.ui import UiSessionStore


def test_rename_updates_title_durably_and_survives_restart(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create("Original")
    renamed = store.rename(session.session_id, "  Renamed  ")

    assert renamed.title == "Renamed"
    restarted = UiSessionStore(store.path).get(session.session_id)
    assert restarted.title == "Renamed"
    assert restarted.messages == ()


def test_newest_rename_wins_in_projection(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create("First")
    store.rename(session.session_id, "Second")
    latest = store.rename(session.session_id, "Third")

    assert latest.title == "Third"
    assert UiSessionStore(store.path).get(session.session_id).title == "Third"


def test_rename_rejects_empty_titles(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create()
    with pytest.raises(ValueError, match="empty"):
        store.rename(session.session_id, "   ")
    with pytest.raises(ValueError, match="empty"):
        store.rename(session.session_id, "")


def test_reopen_restores_archived_session_for_appends(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create("Workspace")
    store.append_message(session.session_id, "user", "before archive")
    store.archive(session.session_id)

    reopened = store.reopen(session.session_id)

    assert reopened.archived is False
    appended = store.append_message(session.session_id, "user", "after reopen")
    assert [message.content for message in appended.messages] == ["before archive", "after reopen"]
    restarted = UiSessionStore(store.path).get(session.session_id)
    assert restarted.archived is False
    assert restarted.messages[-1].content == "after reopen"


def test_reopen_rejects_sessions_that_are_not_archived(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create()
    with pytest.raises(ValueError, match="not archived"):
        store.reopen(session.session_id)


def test_archive_after_rename_keeps_renamed_title(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create("A")
    store.rename(session.session_id, "B")
    archived = store.archive(session.session_id)

    assert archived.title == "B"
    assert archived.archived is True
