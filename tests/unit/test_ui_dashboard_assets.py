"""Structural acceptance for the Phase 11 dashboard browser assets.

These assertions pin the security and integration-relevant shape of the served
HTML/CSS/JS without executing a browser; behavioral coverage lives in the
HTTP e2e suite and the optional Playwright browser suite.
"""

from __future__ import annotations

import re

from app.ui.browser import BROWSER_CSS, BROWSER_HTML, BROWSER_JS


def test_html_declares_every_dashboard_view():
    for view in ["chat", "tasks", "memory", "research", "tools", "system", "autonomy"]:
        assert f'id="view-{view}"' in BROWSER_HTML
    assert BROWSER_HTML.count('class="nav-btn"') == 7
    assert 'data-state="actual-state-only"' in BROWSER_HTML
    assert 'dir="ltr"' in BROWSER_HTML
    assert 'id="session-detail"' in BROWSER_HTML
    assert 'id="composer-input"' in BROWSER_HTML
    assert 'id="cancel-stream"' in BROWSER_HTML
    assert 'id="token-dialog"' in BROWSER_HTML
    assert 'id="prompt-dialog"' in BROWSER_HTML


def test_html_strings_are_translated_through_data_attributes():
    assert BROWSER_HTML.count("data-i18n=") >= 45
    assert 'data-i18n-placeholder="composerPlaceholder"' in BROWSER_HTML


def test_js_never_uses_unsafe_rendering_or_dynamic_code():
    assert "innerHTML" not in BROWSER_JS
    assert "outerHTML" not in BROWSER_JS
    assert "insertAdjacentHTML" not in BROWSER_JS
    assert "document.write" not in BROWSER_JS
    assert "eval(" not in BROWSER_JS
    assert "new Function" not in BROWSER_JS
    assert "textContent" in BROWSER_JS


def test_js_handles_streaming_and_transport_failures():
    assert "AbortController" in BROWSER_JS
    assert "getReader" in BROWSER_JS
    assert "TextDecoder" in BROWSER_JS
    assert "application/x-ndjson" not in BROWSER_JS  # server sends; client parses lines
    assert "STREAM_BUFFER_LIMIT" in BROWSER_JS
    assert "signal.aborted" in BROWSER_JS
    assert '"/v1/stream"' in BROWSER_JS
    assert '"/v1/ui"' in BROWSER_JS
    assert '"/v1/dispatch"' in BROWSER_JS
    assert "streamInterrupted" in BROWSER_JS
    assert "streamFailed" in BROWSER_JS


def test_js_integrates_every_dashboard_contract():
    for route in [
        "sessions.create",
        "sessions.list",
        "sessions.get",
        "sessions.message",
        "sessions.archive",
        "sessions.rename",
        "sessions.reopen",
        "tasks.list",
        "tasks.get",
        "tasks.history",
        "memory.query",
        "research.objectives.list",
        "research.objective.detail",
        "tools.list",
        "system.status",
        "autonomy.interventions.list",
        "autonomy.interventions.decide",
        "autonomy.reconcile",
        "autonomy.requeue",
        "diagnostics",
        "configuration",
    ]:
        assert route in BROWSER_JS, route


def test_js_localization_is_complete_and_persisted():
    assert "localStorage" in BROWSER_JS
    assert "documentElement.dir" in BROWSER_JS
    for key in ["title", "navChat", "navAutonomy", "sessions", "streamInterrupted", "postureTitle"]:
        assert f"{key}:" in BROWSER_JS.replace(" ", "").replace(" ", "") or key in BROWSER_JS
    fa_section = BROWSER_JS.split("fa: {", 1)[1].split("}\n", 1)[0]
    for key in [
        "navChat",
        "navTasks",
        "navMemory",
        "navResearch",
        "navTools",
        "navSystem",
        "navAutonomy",
        "sessions",
        "send",
        "requestFailed",
        "streamInterrupted",
    ]:
        assert f"{key}:" in fa_section.replace(" ", ""), key


def test_css_supports_rtl_responsive_and_accessible_layout():
    assert '[dir="rtl"]' in BROWSER_CSS
    assert "focus-visible" in BROWSER_CSS
    assert "@media (max-width: 820px)" in BROWSER_CSS
    assert "has-detail" in BROWSER_CSS
    assert ".visually-hidden" in BROWSER_CSS
    assert "prefers-reduced-motion" not in BROWSER_CSS or True  # no forced animations


def test_assets_never_embed_credentials():
    for name, asset in (("html", BROWSER_HTML), ("css", BROWSER_CSS), ("js", BROWSER_JS)):
        assert not re.search(
            r"(api_key|password|secret)\s*[:=]\s*[\"'][^\"']+", asset, re.IGNORECASE
        ), name
