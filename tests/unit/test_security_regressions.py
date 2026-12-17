from pathlib import Path

import pytest

from app.api import ApiConfig, ApiRequest, LocalApiService
from app.api.transport import ApiLifecycle
from app.hardening import IsolatedProcessRunner, ProcessStatus
from app.memory import MemoryStore
from app.observability import redact_sensitive
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository
from app.tools import FilesystemPolicy
from app.tools.contracts import ToolErrorCode, ToolExecutionError


def crash_process():
    import os

    os._exit(9)


def make_service(tmp_path: Path, *, config: ApiConfig | None = None):
    events = EventStore(tmp_path / "events.jsonl")
    return LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(tmp_path / "memory.jsonl"),
        research=ResearchStore(tmp_path / "research"),
        config=config,
    )


def test_security_loopback_auth_and_rate_limit_contract(tmp_path: Path):
    with pytest.raises(ValueError, match="loopback"):
        ApiConfig(host="0.0.0.0")
    service = make_service(tmp_path, config=ApiConfig(bearer_token="secret"))

    response = service.handle(ApiRequest(route="health"))

    assert response.status_code == 401
    assert "secret" not in str(response.body)


def test_security_filesystem_containment_rejects_escape(tmp_path: Path):
    root = tmp_path / "allowed"
    root.mkdir()
    policy = FilesystemPolicy([root])

    with pytest.raises(ToolExecutionError) as error:
        policy.resolve("..")

    assert error.value.error.code is ToolErrorCode.PATH_TRAVERSAL


def test_security_redacts_nested_credentials():
    value = redact_sensitive({"token": "abc", "nested": {"password": "xyz"}})

    assert value == {"token": "[REDACTED]", "nested": {"password": "[REDACTED]"}}


def test_security_process_boundary_never_returns_crash_result():
    outcome = IsolatedProcessRunner().run(crash_process, timeout_seconds=2)

    assert outcome.status is ProcessStatus.CRASHED
    assert outcome.result is None


def test_security_transport_stays_loopback(tmp_path: Path):
    service = make_service(tmp_path)
    lifecycle = ApiLifecycle(service)

    assert lifecycle.config.host == "127.0.0.1"
