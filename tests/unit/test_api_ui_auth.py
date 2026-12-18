"""Security regression: /v1/ui must respect the optional bearer token (Phase 11)."""

import json
from http.client import HTTPConnection
from pathlib import Path

from app.api import ApiConfig, ApiLifecycle, LocalApiService
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository
from app.ui import UiSessionStore, UiTransport


def _lifecycle(root: Path, token: str | None) -> ApiLifecycle:
    events = EventStore(root / "events.jsonl")
    service = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(root / "memory.jsonl"),
        research=ResearchStore(root / "research"),
        config=ApiConfig(bearer_token=token),
    )
    return ApiLifecycle(
        service, ApiConfig(bearer_token=token), UiTransport(UiSessionStore(root / "s.jsonl"))
    )


def _ui_request(address: tuple[str, int], body: dict, *, token: str | None = None):
    connection = HTTPConnection(address[0], address[1], timeout=5)
    payload = dict(body)
    if token is not None:
        payload["bearer_token"] = token
    connection.request(
        "POST",
        "/v1/ui",
        body=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def test_ui_routes_reject_requests_without_the_required_token(tmp_path: Path):
    lifecycle = _lifecycle(tmp_path, "integration-secret")
    address = lifecycle.start()
    try:
        missing_status, missing = _ui_request(address, {"route": "sessions.list"})
        wrong_status, wrong = _ui_request(address, {"route": "sessions.list"}, token="nope")
        valid_status, valid = _ui_request(
            address, {"route": "sessions.list"}, token="integration-secret"
        )
    finally:
        lifecycle.stop()

    assert missing_status == 401
    assert missing["error"] == "unauthorized"
    assert wrong_status == 401
    assert valid_status == 200
    assert valid["body"] == []


def test_ui_routes_stay_open_without_bearer_configuration(tmp_path: Path):
    lifecycle = _lifecycle(tmp_path, None)
    address = lifecycle.start()
    try:
        status, body = _ui_request(address, {"route": "sessions.list"})
    finally:
        lifecycle.stop()

    assert status == 200
    assert body["body"] == []
