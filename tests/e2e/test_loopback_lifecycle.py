import json
from http.client import HTTPConnection
from pathlib import Path

from app.api import ApiConfig, ApiLifecycle, LocalApiService
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository


def _request(address: tuple[str, int], body: dict, *, token: str | None = None):
    connection = HTTPConnection(address[0], address[1], timeout=5)
    payload = dict(body)
    if token is not None:
        payload["bearer_token"] = token
    encoded = json.dumps(payload).encode("utf-8")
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


def _service(root: Path, token: str) -> LocalApiService:
    events = EventStore(root / "events.jsonl")
    return LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(root / "memory.jsonl"),
        research=ResearchStore(root / "research"),
        config=ApiConfig(bearer_token=token),
    )


def test_loopback_api_persists_state_across_restart_and_fails_closed(tmp_path: Path):
    token = "integration-secret"
    first = ApiLifecycle(_service(tmp_path, token))
    address = first.start()
    try:
        unauthorized_status, unauthorized = _request(
            address, {"route": "tasks.create", "payload": {"objective": "private"}}
        )
        assert unauthorized_status == 401
        assert unauthorized["body"]["error"] == "unauthorized"

        task_status, task_response = _request(
            address,
            {
                "route": "tasks.create",
                "payload": {
                    "objective": "persist through loopback",
                    "success_criteria": ["restart visible"],
                    "task_id": "e2e-task",
                },
            },
            token=token,
        )
        assert task_status == 200
        assert task_response["body"]["task_id"] == "e2e-task"

        history_status, history_response = _request(
            address,
            {"route": "tasks.history", "payload": {"task_id": "e2e-task"}},
            token=token,
        )
        assert history_status == 200
        assert [event["event_type"] for event in history_response["body"]] == ["task.created"]
    finally:
        first.stop()

    second = ApiLifecycle(_service(tmp_path, token))
    restarted_address = second.start()
    try:
        get_status, get_response = _request(
            restarted_address,
            {"route": "tasks.get", "payload": {"task_id": "e2e-task"}},
            token=token,
        )
        assert get_status == 200
        assert get_response["body"]["task_id"] == "e2e-task"
        assert get_response["body"]["user_objective"] == "persist through loopback"

        malformed_status, malformed = _request(
            restarted_address,
            {"route": "memory.query", "payload": {"limit": 0}},
            token=token,
        )
        assert malformed_status == 400
        assert malformed["body"]["error"] == "invalid_request"
    finally:
        second.stop()
