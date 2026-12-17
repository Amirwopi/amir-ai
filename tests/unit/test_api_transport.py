import json
from http.client import HTTPConnection
from pathlib import Path

from app.api import ApiConfig, ApiLifecycle, LocalApiService
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository


def make_service(tmp_path: Path) -> LocalApiService:
    events = EventStore(tmp_path / "events.jsonl")
    return LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        config=ApiConfig(bearer_token="secret"),
    )


def request(address: tuple[str, int], method: str, path: str, body: dict | None = None):
    connection = HTTPConnection(address[0], address[1], timeout=5)
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if payload else {}
    connection.request(method, path, body=payload, headers=headers)
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def test_loopback_transport_routes_dispatch_and_stops(tmp_path: Path):
    lifecycle = ApiLifecycle(make_service(tmp_path))

    address = lifecycle.start()
    health_status, health_body = request(address, "GET", "/healthz")
    dispatch_status, dispatch_body = request(
        address,
        "POST",
        "/v1/dispatch",
        {
            "route": "health",
            "bearer_token": "secret",
            "client_id": "test",
        },
    )

    assert lifecycle.running
    assert address[0] in {"127.0.0.1", "::1"}
    assert health_status == 200
    assert health_body["status"] == "ok"
    assert dispatch_status == 200
    assert dispatch_body["body"]["status"] == "ok"

    lifecycle.stop()
    assert not lifecycle.running
    lifecycle.stop()


def test_transport_rejects_unknown_route_and_bad_json(tmp_path: Path):
    lifecycle = ApiLifecycle(make_service(tmp_path))
    address = lifecycle.start()
    try:
        not_found, _ = request(address, "GET", "/unknown")
        bad_status, _ = request(address, "POST", "/v1/dispatch", {"bad": True})
    finally:
        lifecycle.stop()

    assert not_found == 404
    assert bad_status == 400
