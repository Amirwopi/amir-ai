from pathlib import Path

import pytest

from app.memory import PrivacyClass
from app.ui import UiSessionStore


def test_ui_session_store_persists_messages_tasks_and_archive(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create("Workspace")
    store.append_message(session.session_id, "user", "Inspect", task_id="task-1")
    store.append_message(session.session_id, "assistant", "Ready", task_id="task-1")
    archived = store.archive(session.session_id)

    reopened = UiSessionStore(store.path).get(session.session_id)

    assert archived.archived
    assert reopened.title == "Workspace"
    assert [message.content for message in reopened.messages] == ["Inspect", "Ready"]
    assert reopened.task_ids == ("task-1",)
    with pytest.raises(ValueError, match="archived"):
        store.append_message(session.session_id, "user", "Nope")


def test_ui_session_store_redacts_sensitive_messages_by_default(tmp_path: Path):
    store = UiSessionStore(tmp_path / "sessions.jsonl")
    session = store.create()
    store.append_message(session.session_id, "user", "public")
    store.append_message(session.session_id, "system", "secret", privacy=PrivacyClass.SENSITIVE)

    visible = store.get(session.session_id)
    complete = store.get(session.session_id, include_sensitive=True)

    assert [message.content for message in visible.messages] == ["public"]
    assert [message.content for message in complete.messages] == ["public", "secret"]
