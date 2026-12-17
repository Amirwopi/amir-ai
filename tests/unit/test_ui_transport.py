from pathlib import Path

import pytest

from app.ui import (
    UiRequest,
    UiRoute,
    UiSessionStore,
    UiTransport,
    project_stream_events,
)


def test_ui_transport_handles_typed_session_routes(tmp_path: Path):
    transport = UiTransport(UiSessionStore(tmp_path / "sessions.jsonl"))
    created = transport.handle(UiRequest(route=UiRoute.SESSION_CREATE, title="Chat"))
    session_id = created.body.session_id
    message = transport.handle(
        UiRequest(
            route=UiRoute.SESSION_MESSAGE,
            session_id=session_id,
            role="user",
            content="Hello",
            task_id="task-1",
        )
    )
    listed = transport.handle(UiRequest(route=UiRoute.SESSION_LIST))
    archived = transport.handle(UiRequest(route=UiRoute.SESSION_ARCHIVE, session_id=session_id))

    assert message.body.messages[0].content == "Hello"
    assert listed.body[0].task_ids == ("task-1",)
    assert archived.body.archived


def test_ui_stream_projection_is_bounded_and_terminal():
    events = list(project_stream_events(["one", "دو"], max_chunks=2, max_bytes=100))

    assert [event.text for event in events] == ["one", "دو", ""]
    assert events[-1].done
    with pytest.raises(ValueError, match="chunk limit"):
        list(project_stream_events(["one", "two"], max_chunks=1))
