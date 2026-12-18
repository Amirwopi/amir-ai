import json
from http.client import HTTPConnection
from pathlib import Path

from app.api import ApiConfig, ApiLifecycle, LocalApiService
from app.memory import MemoryStore, PrivacyClass
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository
from app.tools import build_readonly_registry
from app.ui import UiSessionStore, UiTransport


def _service(root: Path) -> LocalApiService:
    events = EventStore(root / "events.jsonl")
    return LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(root / "memory.jsonl"),
        research=ResearchStore(root / "research"),
    )


def _request(address: tuple[str, int], route: str, **payload):
    connection = HTTPConnection(address[0], address[1], timeout=5)
    encoded = json.dumps({"route": route, **payload}).encode("utf-8")
    connection.request(
        "POST",
        "/v1/ui",
        body=encoded,
        headers={"Content-Type": "application/json"},
    )
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def _dispatch(address: tuple[str, int], route: str, **payload):
    connection = HTTPConnection(address[0], address[1], timeout=5)
    encoded = json.dumps({"route": route, "payload": payload}).encode("utf-8")
    connection.request(
        "POST",
        "/v1/dispatch",
        body=encoded,
        headers={"Content-Type": "application/json"},
    )
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def _lifecycle(root: Path) -> ApiLifecycle:
    return ApiLifecycle(
        _service(root),
        ApiConfig(),
        UiTransport(UiSessionStore(root / "sessions.jsonl")),
    )


def test_browser_session_lifecycle_is_durable_and_actual_state_only(tmp_path: Path):
    first = _lifecycle(tmp_path)
    address = first.start()
    try:
        page_connection = HTTPConnection(address[0], address[1], timeout=5)
        page_connection.request("GET", "/")
        page = page_connection.getresponse()
        html = page.read().decode()
        page_connection.request("GET", "/app.js")
        script = page_connection.getresponse()
        javascript = script.read().decode()
        page_connection.close()

        create_status, created = _request(address, "sessions.create", title="E2E session")
        session_id = created["body"]["session_id"]
        message_status, messaged = _request(
            address,
            "sessions.message",
            session_id=session_id,
            role="user",
            content="actual message",
            task_id="browser-task",
        )
        sensitive_status, _ = _request(
            address,
            "sessions.message",
            session_id=session_id,
            role="system",
            content="private note",
            privacy=PrivacyClass.SENSITIVE.value,
        )
    finally:
        first.stop()

    assert page.status == 200
    assert 'data-state="actual-state-only"' in html
    assert 'dir="ltr"' in html
    assert script.status == 200
    assert "textContent" in javascript
    assert "innerHTML" not in javascript
    assert create_status == 200
    assert message_status == 200
    assert sensitive_status == 200
    assert messaged["body"]["messages"][0]["content"] == "actual message"
    assert messaged["body"]["task_ids"] == ["browser-task"]

    second = _lifecycle(tmp_path)
    restarted_address = second.start()
    try:
        list_status, listed = _request(restarted_address, "sessions.list")
        get_status, session = _request(
            restarted_address,
            "sessions.get",
            session_id=session_id,
        )
    finally:
        second.stop()

    assert list_status == 200
    assert get_status == 200
    assert listed["body"][0]["session_id"] == session_id
    assert session["body"]["title"] == "E2E session"
    assert [item["content"] for item in session["body"]["messages"]] == ["actual message"]


def test_browser_ui_rejects_malformed_and_unknown_session_requests(tmp_path: Path):
    lifecycle = _lifecycle(tmp_path)
    address = lifecycle.start()
    try:
        connection = HTTPConnection(address[0], address[1], timeout=5)
        connection.request(
            "POST",
            "/v1/ui",
            body=json.dumps({"route": "sessions.get"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        missing_id = connection.getresponse()
        missing_id.read()
        connection.request(
            "POST",
            "/v1/ui",
            body=json.dumps({"route": "sessions.get", "session_id": "missing"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        unknown = connection.getresponse()
        unknown.read()
        connection.close()
    finally:
        lifecycle.stop()

    assert missing_id.status == 400
    assert unknown.status == 400


def test_browser_rename_reopen_and_dashboard_routes_persist_across_restart(tmp_path: Path):
    first = _lifecycle(tmp_path)
    address = first.start()
    try:
        _, created = _request(address, "sessions.create", title="Workspace")
        session_id = created["body"]["session_id"]
        _, renamed = _request(address, "sessions.rename", session_id=session_id, title="Reviewed")
        _, archived = _request(address, "sessions.archive", session_id=session_id)
        _, reopened = _request(address, "sessions.reopen", session_id=session_id)
    finally:
        first.stop()

    assert renamed["body"]["title"] == "Reviewed"
    assert archived["body"]["archived"] is True
    assert reopened["body"]["archived"] is False

    second = _lifecycle(tmp_path)
    address = second.start()
    try:
        _, session = _request(address, "sessions.get", session_id=session_id)
        tasks_status, tasks = _dispatch(address, "tasks.list", limit=10)
        status_status, status = _dispatch(address, "system.status")
    finally:
        second.stop()

    assert session["body"]["title"] == "Reviewed"
    assert session["body"]["archived"] is False
    assert tasks_status == 200
    assert tasks["body"] == []
    assert status_status == 200
    assert status["body"]["permissions"]["api_loopback_only"] is True
    assert status["body"]["availability"]["stream"] is False
    assert status["body"]["pause"] == {"available": False, "paused": None}


def test_dashboard_dispatch_routes_serve_real_state(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    service = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        tools=build_readonly_registry(events, [tmp_path]),
    )
    lifecycle = ApiLifecycle(
        service,
        ApiConfig(),
        UiTransport(UiSessionStore(tmp_path / "sessions.jsonl")),
    )
    address = lifecycle.start()
    try:
        _dispatch(
            address,
            "tasks.create",
            objective="dash objective",
            task_id="dash-task",
            session_id="sess-1",
        )
        tasks_status, tasks = _dispatch(address, "tasks.list", limit=10)
        research_status, _ = _dispatch(
            address,
            "research.objective.create",
            question="Q",
            max_sources=5,
            max_content_bytes=4096,
        )
        objectives_status, objectives = _dispatch(address, "research.objectives.list", limit=10)
        objective_id = objectives["body"][0]["objective_id"]
        detail_status, detail = _dispatch(
            address, "research.objective.detail", objective_id=objective_id
        )
        status_status, status = _dispatch(address, "system.status")
    finally:
        lifecycle.stop()

    assert tasks_status == 200
    assert [task["task_id"] for task in tasks["body"]] == ["dash-task"]
    assert tasks["body"][0]["session_id"] == "sess-1"
    assert research_status == 200
    assert objectives_status == 200
    assert objectives["body"][0]["source_count"] == 0
    assert detail_status == 200
    assert detail["body"]["objective"]["objective_id"] == objective_id
    assert status_status == 200
    assert status["body"]["availability"]["tools"] is True
    assert status["body"]["autonomy"] == {"queue": None, "interventions": None}
