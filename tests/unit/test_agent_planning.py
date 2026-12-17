from pathlib import Path

import pytest

from app.agent import AgentBudgets, AgentCore, TaskAnalyzer
from app.inference import ChatResult, ModelCapabilities, ModelInfo
from app.persistence import EventStore
from app.tasks import CheckpointStore
from app.tools import build_readonly_registry


class FakeProvider:
    def __init__(self, content: str | list[str], *, structured_json: bool = True) -> None:
        self.contents = [content] if isinstance(content, str) else list(content)
        self.structured_json = structured_json
        self.calls = 0

    async def get_model_info(self, model: str | None = None) -> ModelInfo:
        return ModelInfo(
            identifier="fake",
            capabilities=ModelCapabilities(structured_json=self.structured_json),
        )

    async def chat(self, messages, **kwargs) -> ChatResult:
        content = self.contents[min(self.calls, len(self.contents) - 1)]
        self.calls += 1
        return ChatResult(model="fake", content=content)


@pytest.mark.anyio
async def test_analyzer_fails_closed_when_structured_output_is_not_advertised(tmp_path: Path):
    analyzer = TaskAnalyzer()
    events = EventStore(tmp_path / "events.jsonl")
    from app.tasks import TaskRepository

    task = TaskRepository(events).create("read a note", task_id="analysis-task")
    result = await analyzer.analyze(
        task,
        provider=FakeProvider("not used", structured_json=False),
        budgets=AgentBudgets(),
    )

    assert not result.supported
    assert result.error is not None
    assert result.error.code.value == "unsupported_inference_planning"


@pytest.mark.anyio
async def test_prepare_validates_provider_plan_before_execution(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path)
    task = core.submit("read a note", task_id="prepare-task")
    provider = FakeProvider(
        [
            '{"supported":true,"requires_clarification":false,'
            '"clarification_questions":[],"objective":"read a note",'
            '"explicit_plan_supplied":false}',
            "{}",
        ]
    )

    preparation = await core.prepare(task.task_id, provider=provider)

    assert preparation.analysis.supported
    assert preparation.planning is not None
    assert not preparation.planning.succeeded
    assert preparation.planning.error is not None
    assert preparation.planning.error.code.value == "invalid_plan"
    assert not any(event.event_type == "tool.invocation" for event in events.list_records())


@pytest.mark.anyio
async def test_prepare_halts_for_clarification_then_continues_with_answers(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path)
    task = core.submit("inspect it", task_id="clarify-task")
    provider = FakeProvider(
        [
            '{"supported":true,"requires_clarification":true,'
            '"clarification_questions":["Which path?"],"objective":"inspect it",'
            '"explicit_plan_supplied":false}',
            '{"supported":true,"requires_clarification":false,'
            '"clarification_questions":[],"objective":"inspect workspace",'
            '"explicit_plan_supplied":false}',
            '{"objective":"inspect workspace","metadata":{"task_id":"clarify-task"},'
            '"steps":[{"step_id":"meta","tool_name":"filesystem.file_metadata",'
            '"arguments":{"path":"."},"depends_on":[]}]}',
        ]
    )

    waiting = await core.prepare(task.task_id, provider=provider)

    assert waiting.analysis.requires_clarification
    assert core.task(task.task_id).status.value == "awaiting_clarification"
    assert any(
        event.event_type == "task.clarification_requested" for event in events.list_records()
    )

    prepared = await core.prepare(
        task.task_id,
        provider=provider,
        clarification_answers={"Which path?": "."},
    )

    assert prepared.planning is not None
    assert prepared.planning.succeeded
    assert core.task(task.task_id).status.value == "analyzing"


@pytest.mark.anyio
async def test_prepare_accepts_valid_provider_json_plan(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path)
    task = core.submit("inspect workspace", task_id="prepare-valid-task")
    provider = FakeProvider(
        [
            '{"supported":true,"requires_clarification":false,'
            '"clarification_questions":[],"objective":"inspect workspace",'
            '"explicit_plan_supplied":false}',
            '{"objective":"inspect workspace","metadata":{"task_id":"prepare-valid-task"},'
            '"steps":[{"step_id":"meta","tool_name":"filesystem.file_metadata",'
            '"arguments":{"path":"."},"depends_on":[]}]}',
        ]
    )

    preparation = await core.prepare(task.task_id, provider=provider)

    assert preparation.planning is not None
    assert preparation.planning.succeeded
    assert preparation.planning.plan is not None
    assert preparation.planning.ordered_step_ids == ["meta"]


@pytest.mark.anyio
async def test_run_prepared_executes_only_valid_provider_plan(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    checkpoints = CheckpointStore(tmp_path / "checkpoints", events)
    registry = build_readonly_registry(events, [tmp_path])
    core = AgentCore(events, checkpoints, registry, workspace_root=tmp_path)
    task = core.submit("inspect workspace", task_id="run-prepared-task")
    provider = FakeProvider(
        [
            '{"supported":true,"requires_clarification":false,'
            '"clarification_questions":[],"objective":"inspect workspace",'
            '"explicit_plan_supplied":false}',
            '{"objective":"inspect workspace","metadata":{"task_id":"run-prepared-task"},'
            '"steps":[{"step_id":"meta","tool_name":"filesystem.file_metadata",'
            '"arguments":{"path":"."},"depends_on":[]}]}',
        ]
    )

    result = await core.run_prepared(task.task_id, provider=provider)

    assert result.succeeded
    assert result.status.value == "completed"
    assert (
        len([event for event in events.list_records() if event.event_type == "tool.invocation"])
        == 1
    )
