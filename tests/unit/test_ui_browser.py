import json
from http.client import HTTPConnection
from pathlib import Path

from app.api import ApiConfig, ApiLifecycle, LocalApiService
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository
from app.ui import UiSessionStore, UiTransport


def test_browser_shell_and_ui_routes_are_served(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    service = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
    )
    lifecycle = ApiLifecycle(
        service,
        ApiConfig(),
        UiTransport(UiSessionStore(tmp_path / "sessions.jsonl")),
    )
    address = lifecycle.start()
    try:
        connection = HTTPConnection(address[0], address[1], timeout=5)
        connection.request("GET", "/")
        page = connection.getresponse()
        html = page.read().decode()
        connection.request("GET", "/app.js")
        script = connection.getresponse()
        javascript = script.read().decode()
        connection.request("GET", "/favicon.ico")
        favicon = connection.getresponse()
        favicon.read()
        connection.request(
            "POST",
            "/v1/ui",
            body=json.dumps({"route": "sessions.create", "title": "Browser"}),
            headers={"Content-Type": "application/json"},
        )
        created = connection.getresponse()
        payload = json.loads(created.read())
        connection.close()
    finally:
        lifecycle.stop()

    assert page.status == 200
    assert 'data-state="actual-state-only"' in html
    assert script.status == 200
    assert favicon.status == 204
    assert "textContent" in javascript
    assert "innerHTML" not in javascript
    assert "session-detail" in html
    assert "back-to-sessions" in javascript
    assert "requestFailed" in javascript
    assert created.status == 200
    assert payload["body"]["title"] == "Browser"
