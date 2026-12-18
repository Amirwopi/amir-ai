"""Real-browser E2E for the Phase 11 dashboard (Playwright + Chromium).

These tests drive the actual served HTML/CSS/JS against the real loopback API
with a deterministic fake inference provider. They are skipped when Playwright
is unavailable so the core suite keeps its dependency-free guarantee:

    /home/z/.venv/bin/python -m pytest tests/browser -q   # environment venv
"""

from __future__ import annotations

import asyncio
import json
import sys
from http.client import HTTPConnection
from pathlib import Path

import pytest

pytest.importorskip("playwright")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from playwright.sync_api import expect, sync_playwright  # noqa: E402

from app.api import ApiConfig, ApiLifecycle, LocalApiService  # noqa: E402
from app.autonomy import DurableAutonomyQueue, InterventionStore  # noqa: E402
from app.autonomy.queue import QueueJobStatus  # noqa: E402
from app.memory import (  # noqa: E402
    MemoryKind,
    MemoryProvenance,
    MemoryStore,
)
from app.persistence import EventStore  # noqa: E402
from app.research import ResearchStore  # noqa: E402
from app.tasks import TaskRepository  # noqa: E402
from app.tools import build_readonly_registry  # noqa: E402
from app.ui import UiSessionStore, UiTransport  # noqa: E402


class FakeStreamProvider:
    """Deterministic async provider; never touches a real model server."""

    def __init__(self, chunks: list[str], delay: float = 0.25) -> None:
        self.chunks = chunks
        self.delay = delay

    async def stream_chat(self, messages):
        for chunk in self.chunks:
            yield chunk
            if self.delay:
                await asyncio.sleep(self.delay)


class SlowStreamProvider:
    """Yields one chunk, then stalls so the operator can cancel."""

    async def stream_chat(self, messages):
        yield "partial "
        await asyncio.sleep(30)
        yield "never delivered"


def _http(address: tuple[str, int], path: str, body: dict) -> tuple[int, dict]:
    connection = HTTPConnection(address[0], address[1], timeout=10)
    connection.request(
        "POST",
        path,
        body=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def _ui(address: tuple[str, int], **payload):
    return _http(address, "/v1/ui", payload)


def _dispatch(address: tuple[str, int], route: str, **payload):
    return _http(address, "/v1/dispatch", {"route": route, "payload": payload})


def _make_lifecycle(root: Path, provider=None) -> ApiLifecycle:
    events = EventStore(root / "events.jsonl")
    service = LocalApiService(
        events=events,
        tasks=TaskRepository(events),
        memory=MemoryStore(root / "memory.jsonl"),
        research=ResearchStore(root / "research"),
        tools=build_readonly_registry(events, [root]),
        autonomy_queue=DurableAutonomyQueue(root / "queue.jsonl"),
        interventions=InterventionStore(root / "interventions.jsonl"),
        stream_provider=provider,
    )
    return ApiLifecycle(service, ApiConfig(), UiTransport(UiSessionStore(root / "sessions.jsonl")))


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        context = chromium.new_context(viewport={"width": 1280, "height": 900})
        yield context
        context.close()
        chromium.close()


@pytest.fixture()
def server(tmp_path: Path):
    lifecycle = _make_lifecycle(tmp_path, FakeStreamProvider(["سلام از ", "دستیار محلی"]))
    address = lifecycle.start()
    yield address, tmp_path, lifecycle
    lifecycle.stop()


def _open(context, address: tuple[str, int]):
    page = context.new_page()
    page.goto(f"http://{address[0]}:{address[1]}/")
    expect(page.locator("#app")).to_be_visible()
    return page


def test_dashboard_loads_with_seven_views_and_language_toggle(browser, server):
    address, _, _ = server
    page = _open(browser, address)

    expect(page.locator("h1")).to_have_text("Amir AI")
    for view in ["chat", "tasks", "memory", "research", "tools", "system", "autonomy"]:
        expect(page.locator(f"#view-{view}")).to_be_attached()

    page.locator("#locale").click()
    expect(page.locator("h1")).to_have_text("امیر ای‌آی")
    assert page.evaluate("document.documentElement.dir") == "rtl"
    assert page.evaluate("document.documentElement.lang") == "fa"

    page.reload()
    expect(page.locator("h1")).to_have_text("امیر ای‌آی")
    assert page.evaluate("document.documentElement.dir") == "rtl", (
        "language preference must persist across reloads"
    )

    page.locator("#locale").click()
    expect(page.locator("h1")).to_have_text("Amir AI")
    assert page.evaluate("document.documentElement.dir") == "ltr"
    page.close()


def test_chat_send_stream_and_canonical_persistence(browser, server):
    address, _, _ = server
    page = _open(browser, address)

    page.locator("#new-session").click()
    expect(page.locator("#session-detail")).to_be_visible()

    page.locator("#composer-input").fill("سلام دستور")
    page.locator("#task-id").fill("browser-task-1")
    page.locator("#send").click()

    expect(page.locator("#messages .msg-user")).to_contain_text("سلام دستور")
    expect(page.locator(".msg.streaming")).to_be_visible()
    expect(page.locator("#messages .msg-assistant")).to_contain_text("سلام از دستیار محلی")
    expect(page.locator(".msg.streaming")).to_have_count(0)

    _, listed = _ui(address, route="sessions.list")
    session = listed["body"][0]
    assert [message["role"] for message in session["messages"]] == ["user", "assistant"]
    assert session["messages"][1]["content"] == "سلام از دستیار محلی"
    assert session["task_ids"] == ["browser-task-1"]
    page.close()


def test_stream_cancel_marks_interrupted_without_appending(browser, tmp_path):
    lifecycle = _make_lifecycle(tmp_path, SlowStreamProvider())
    address = lifecycle.start()
    context = browser.browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = _open(context, address)
        page.locator("#new-session").click()
        expect(page.locator("#session-detail")).to_be_visible()
        page.locator("#composer-input").fill("cancel me")
        page.locator("#send").click()
        expect(page.locator(".msg.streaming")).to_be_visible()
        page.locator("#cancel-stream").click()
        expect(page.locator(".msg-note")).to_contain_text("Stream interrupted")
        expect(page.locator(".msg.streaming")).to_have_count(0)

        _, session = _ui(address, route="sessions.list")
        roles = [message["role"] for message in session["body"][0]["messages"]]
        assert roles == ["user"], "cancelled streams must never append assistant turns"
        page.close()
    finally:
        context.close()
        lifecycle.stop()


def test_unavailable_stream_shows_honest_error(browser, tmp_path):
    lifecycle = _make_lifecycle(tmp_path, provider=None)
    address = lifecycle.start()
    context = browser.browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = _open(context, address)
        page.locator("#new-session").click()
        page.locator("#composer-input").fill("no provider")
        page.locator("#send").click()
        expect(page.locator("#messages .msg-user")).to_contain_text("no provider")
        expect(page.locator(".msg-note")).to_contain_text("response stream failed")
        page.close()
    finally:
        context.close()
        lifecycle.stop()


def test_sensitive_messages_are_filtered_in_browser(browser, server):
    address, _, _ = server
    _, created = _ui(address, route="sessions.create", title="Privacy check")
    session_id = created["body"]["session_id"]
    _ui(
        address, route="sessions.message", session_id=session_id, role="user", content="public note"
    )
    _ui(
        address,
        route="sessions.message",
        session_id=session_id,
        role="system",
        content="secret-credential",
        privacy="sensitive",
    )

    page = _open(browser, address)
    page.locator(".session-btn").first.click()
    expect(page.locator("#session-detail")).to_be_visible()
    expect(page.locator("#messages")).to_contain_text("public note")
    assert "secret-credential" not in page.locator("#session-detail").inner_text()
    page.close()


def test_session_rename_archive_reopen_through_ui(browser, server):
    address, _, _ = server
    page = _open(browser, address)
    page.locator("#new-session").click()
    expect(page.locator("#session-detail")).to_be_visible()

    page.locator("#rename-session").click()
    page.locator("#prompt-input").fill("Renamed via browser")
    page.locator("#prompt-ok").click()
    expect(page.locator("#session-title")).to_have_text("Renamed via browser")

    page.locator("#archive-session").click()
    page.locator("#prompt-ok").click()
    expect(page.locator("#reopen-session")).to_be_visible()
    expect(page.locator("#send")).to_be_disabled()

    page.locator("#reopen-session").click()
    expect(page.locator("#reopen-session")).to_be_hidden()
    expect(page.locator("#send")).to_be_enabled()
    page.close()


def test_tasks_memory_research_views_render_real_state(browser, server):
    address, root, _ = server
    _dispatch(
        address, "tasks.create", objective="Browse me", task_id="ui-task", session_id="sess-9"
    )
    store = MemoryStore(root / "memory.jsonl")
    store.upsert(
        "The deployment is loopback-only",
        kind=MemoryKind.FACT,
        provenance=MemoryProvenance(source_type="test"),
        confidence=0.9,
    )
    _dispatch(address, "research.objective.create", question="What is loopback?")

    page = _open(browser, address)

    page.locator('[data-view="tasks"]').click()
    expect(page.locator("#tasks-table")).to_be_visible()
    expect(page.locator("#tasks-body")).to_contain_text("Browse me")
    page.locator("#tasks-body td.clickable").first.click()
    expect(page.locator("#task-detail")).to_be_visible()
    expect(page.locator("#task-detail-fields")).to_contain_text("sess-9")

    page.locator('[data-view="memory"]').click()
    expect(page.locator("#memory-list")).to_contain_text("The deployment is loopback-only")
    expect(page.locator("#memory-list")).to_contain_text("fact")

    page.locator('[data-view="research"]').click()
    expect(page.locator("#research-list")).to_contain_text("What is loopback?")
    page.locator("#research-list .session-btn").first.click()
    expect(page.locator("#research-detail")).to_be_visible()
    page.close()


def test_tools_and_system_views_render_enforced_state(browser, server):
    address, _, _ = server
    page = _open(browser, address)

    page.locator('[data-view="tools"]').click()
    expect(page.locator("#tools-table")).to_be_visible()
    expect(page.locator("#tools-body")).to_contain_text("filesystem.file_metadata")
    expect(page.locator("#posture-fields")).to_contain_text("enabled")

    page.locator('[data-view="system"]').click()
    expect(page.locator("#system-fields")).to_contain_text("127.0.0.1")
    expect(page.locator("#availability-list")).to_contain_text("unavailable")
    expect(page.locator("#availability-list")).to_contain_text("available")
    expect(page.locator("#models-list")).to_contain_text("No active model information")
    page.close()


def test_intervention_acknowledge_flow_through_ui(browser, server):
    address, _, lifecycle = server
    queue = lifecycle.service.autonomy_queue
    interventions = lifecycle.service.interventions
    _dispatch(address, "tasks.create", objective="intervention target", task_id="task-int")
    job = queue.enqueue("task-int")
    queue.transition(job.job_id, QueueJobStatus.REQUIRES_RECONCILIATION, error="stale worker")
    records = interventions.scan(queue)
    assert records, "seed must create one intervention"

    page = _open(browser, address)
    page.locator('[data-view="autonomy"]').click()
    expect(page.locator("#interventions-list")).to_contain_text("stale worker")
    expect(page.locator("#queue-summary")).to_contain_text("requires_reconciliation")

    page.locator("#interventions-list button", has_text="Acknowledge").click()
    page.locator("#prompt-input").fill("operator-amir")
    page.locator("#prompt-ok").click()
    expect(page.locator("#interventions-list")).to_contain_text("acknowledged")
    expect(page.locator("#interventions-list")).to_contain_text("operator-amir")

    _, listed = _dispatch(address, "autonomy.interventions.list")
    assert listed["body"][0]["status"] == "acknowledged"
    assert listed["body"][0]["operator"] == "operator-amir"
    page.close()


def test_server_restart_preserves_sessions_in_browser(browser, tmp_path):
    context = browser.browser.new_context(viewport={"width": 1280, "height": 900})
    first = _make_lifecycle(tmp_path, FakeStreamProvider(["ok"]))
    address = first.start()
    page = context.new_page()
    page.goto(f"http://{address[0]}:{address[1]}/")
    expect(page.locator("#app")).to_be_visible()
    page.locator("#new-session").click()
    page.locator("#composer-input").fill("durable message")
    page.locator("#send").click()
    expect(page.locator("#messages .msg-user")).to_contain_text("durable message")
    expect(page.locator("#messages .msg-assistant")).to_contain_text("ok")
    first.stop()

    second = _make_lifecycle(tmp_path, FakeStreamProvider(["ok"]))
    address = second.start()
    try:
        page.goto(f"http://{address[0]}:{address[1]}/")
        expect(page.locator("#sessions")).to_contain_text("New session", timeout=10000)
        page.locator(".session-btn").first.click()
        expect(page.locator("#messages .msg-user")).to_contain_text("durable message")
        expect(page.locator("#messages .msg-assistant")).to_contain_text("ok")
        page.close()
    finally:
        context.close()
        second.stop()


def test_narrow_viewport_stays_scroll_free_and_persian_layout_works(browser, server):
    address, _, _ = server
    context = browser.browser.new_context(viewport={"width": 375, "height": 800})
    page = context.new_page()
    page.goto(f"http://{address[0]}:{address[1]}/")
    expect(page.locator("#app")).to_be_visible()
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 1, "mobile layout must not introduce horizontal scrolling"

    page.locator("#locale").click()
    assert page.evaluate("document.documentElement.dir") == "rtl"
    overflow_rtl = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow_rtl <= 1
    context.close()


def test_keyboard_interaction_sends_messages_and_focus_is_visible(browser, server):
    address, _, _ = server
    page = _open(browser, address)
    page.locator("#new-session").click()
    expect(page.locator("#session-detail")).to_be_visible()
    page.locator("#composer-input").focus()
    page.keyboard.type("typed by keyboard")
    page.keyboard.press("Enter")
    expect(page.locator("#messages .msg-user")).to_contain_text("typed by keyboard")

    nav = page.locator('[data-view="system"]')
    nav.focus()
    outline_style = nav.evaluate("node => getComputedStyle(node).outlineStyle")
    assert outline_style != "none", "focus must be visible for keyboard operators"
    page.keyboard.press("Enter")
    expect(page.locator("#system-fields")).to_be_visible()
    page.close()
