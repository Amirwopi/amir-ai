from pathlib import Path

from pydantic import BaseModel

from app.api import ApiConfig, ApiRequest, LocalApiService
from app.config import Settings
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository
from app.tools import (
    ToolContract,
    ToolPermission,
    ToolRegistry,
    ToolRisk,
)


def make_service(tmp_path: Path, *, config: ApiConfig | None = None) -> LocalApiService:
    events = EventStore(tmp_path / "events.jsonl")
    return LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        config=config,
    )


class ToolArgs(BaseModel):
    path: str


class ToolResultModel(BaseModel):
    size: int


def test_api_health_task_history_research_and_audit(tmp_path: Path):
    service = make_service(tmp_path)

    health = service.handle(ApiRequest(route="health"))
    created = service.handle(ApiRequest(route="tasks.create", payload={"objective": "inspect"}))
    task_id = created.body["task_id"]
    history = service.handle(ApiRequest(route="tasks.history", payload={"task_id": task_id}))
    research = service.handle(
        ApiRequest(route="research.objective.create", payload={"question": "Question"})
    )

    assert health.status_code == 200
    assert created.status_code == 200
    assert history.status_code == 200
    assert len(history.body) == 1
    assert research.status_code == 200
    assert len(service.events.list_records()) == 5


def test_api_tools_discovery_and_validation_never_invokes_handler(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    registry = ToolRegistry(events)
    invoked = False

    def handler(arguments, context):
        nonlocal invoked
        invoked = True
        return ToolResultModel(size=1)

    registry.register(
        ToolContract(
            name="file.inspect",
            version="1.0.0",
            description="Inspect a file",
            args_model=ToolArgs,
            result_model=ToolResultModel,
            permissions=frozenset({ToolPermission.FILESYSTEM_READ}),
            risk=ToolRisk.READ_ONLY,
        ),
        handler,
    )
    service = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        tools=registry,
    )

    listed = service.handle(ApiRequest(route="tools.list"))
    described = service.handle(ApiRequest(route="tools.describe", payload={"name": "file.inspect"}))
    validated = service.handle(
        ApiRequest(
            route="tools.validate",
            payload={"name": "file.inspect", "arguments": {"path": "a.txt"}},
        )
    )

    assert listed.status_code == 200
    assert listed.body[0]["name"] == "file.inspect"
    assert described.status_code == 200
    assert described.body["args_schema"]["properties"]["path"]["type"] == "string"
    assert validated.status_code == 200
    assert not invoked
    assert all(event.event_type == "api.request" for event in events.list_records())


def test_api_authorization_rate_limit_and_validation(tmp_path: Path):
    service = make_service(
        tmp_path,
        config=ApiConfig(bearer_token="secret", requests_per_window=1),
    )

    unauthorized = service.handle(ApiRequest(route="health"))
    authorized = service.handle(ApiRequest(route="health", bearer_token="secret"))
    limited = service.handle(ApiRequest(route="health", bearer_token="secret"))
    invalid = service.handle(
        ApiRequest(route="tasks.create", payload={"objective": ""}, bearer_token="secret")
    )

    assert unauthorized.status_code == 401
    assert authorized.status_code == 200
    assert limited.status_code == 429
    assert invalid.status_code == 429


def test_api_read_only_diagnostics_models_and_redacted_configuration(tmp_path: Path):
    service = LocalApiService(
        events=EventStore(tmp_path / "events.jsonl"),
        tasks=TaskRepository(EventStore(tmp_path / "tasks-events.jsonl")),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        settings=Settings(api_key="secret", model="local-model"),
        diagnostics_provider=lambda: {"server": "ready", "latency_ms": 4},
        models_provider=lambda: [{"id": "local-model", "ready": True}],
    )

    diagnostics = service.handle(ApiRequest(route="diagnostics"))
    models = service.handle(ApiRequest(route="models"))
    configuration = service.handle(ApiRequest(route="configuration"))

    assert diagnostics.body["server"] == "ready"
    assert models.body[0]["id"] == "local-model"
    assert configuration.body["model"] == "local-model"
    assert configuration.body["api_key_configured"] is True
    assert "secret" not in str(configuration.body)


def test_api_config_rejects_non_loopback_host():
    try:
        ApiConfig(host="0.0.0.0")
    except ValueError as exc:
        assert "loopback" in str(exc)
    else:
        raise AssertionError("non-loopback API host was accepted")
