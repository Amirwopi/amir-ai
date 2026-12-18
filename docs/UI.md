# Local UI (Phase 11)

The local UI is a dependency-free, loopback-only browser dashboard served
directly by the existing local API transport. The backend remains the single
authority: the browser renders canonical state, never stores authoritative
task, memory, permission, or execution state, and every operator action goes
through the same backend authorization, approval, validation, and audit
mechanisms as the API.

## Architecture

```
Browser (vanilla JS SPA, no build step, no framework)
  ├─ /                → app/ui/browser_html.py   (document shell)
  ├─ /app.css         → app/ui/browser_css.py    (theme, RTL, responsive)
  ├─ /app.js          → app/ui/browser_js.py     (views, i18n, API client)
  ├─ POST /v1/ui      → app/ui/transport.py      (durable session events)
  ├─ POST /v1/dispatch→ app/api/service.py       (canonical read routes)
  └─ POST /v1/stream  → app/api/streaming.py     (bounded NDJSON chat stream)
```

- `app/ui/browser.py` composes and re-exports the three asset modules.
- The JS keeps UI state separate from application state: `state` holds view
  data fetched from the backend; durable session events live in
  `UiSessionStore` (append-only JSONL), tasks/memory/research/tools live in
  their canonical stores.
- All untrusted content is rendered with `textContent` / `createElement`;
  `innerHTML`, `outerHTML`, `eval`, and `document.write` are never used and
  regression-tested (`tests/unit/test_ui_dashboard_assets.py`).
- External research links are validated to `http`/`https` and rendered with
  `rel="noopener noreferrer"`.

## Dashboard views

| View | Source of truth | Notes |
| --- | --- | --- |
| Chat | `UiSessionStore` via `sessions.*` routes | create/rename/archive/reopen, message timestamps, task association, streaming, cancel, interrupted/failed states |
| Tasks | `tasks.list` / `tasks.get` / `tasks.history` | newest-first bounded listing, lifecycle chips, history events |
| Memory | `memory.query` | kind filter, confidence/score, provenance, privacy labels; sensitive records filtered server-side by default |
| Research | `research.objectives.list` / `research.objective.detail` | objectives with source/evidence/citation counts, trust labels, navigable links |
| Tools | `tools.list` + `system.status.permissions` | contracts, risk classes, approval gating, enforced posture |
| System | `system.status`, `diagnostics`, `configuration` | real health counts, availability flags, pause state, model info when configured |
| Autonomy | `autonomy.interventions.list` / `.decide`, `autonomy.reconcile` / `.requeue`, queue summary from `system.status` | operator decisions require a named operator and use the backend's fail-closed stores |

Unavailable subsystems are rendered explicitly as *unavailable* instead of
being hidden or fabricated. The browser never grants permissions; approval
decisions are written only through the backend intervention store.

## Session lifecycle contracts

`UiSessionStore` is an append-only event store (`created`, `message`,
`archived`, `renamed`, `reopened`). The newest rename decides the displayed
title; the newest archive/reopen decides whether appends are allowed.
Renaming and reopening survive restarts because they are durable events, not
in-browser state.

## Persian / English localization

- Centralized dictionaries (`I18N.en` / `I18N.fa`) cover every UI string;
  HTML carries `data-i18n` / `data-i18n-placeholder` keys only.
- Language preference persists in `localStorage` (`amir.ui.locale`) as a
  non-authoritative convenience; switching updates `<html lang>`/`dir` and
  re-renders all localized content without losing the current session.
- Persian mode switches the whole document to RTL; identifiers, code blocks,
  and API fields stay LTR (`direction: ltr` on code output, `overflow-wrap`
  and logical CSS properties elsewhere).

## Streaming behavior

`POST /v1/stream` emits NDJSON chunks. The client:

- reads incrementally with a `ReadableStream` reader and bounded line buffer
  (`STREAM_BUFFER_LIMIT`, 1 MB) — no unbounded memory growth;
- deduplicates by `sequence`;
- renders a transient streaming bubble, then replaces it with the canonical
  assistant message appended through `sessions.message` on successful
  completion;
- marks failed/interrupted/cancelled streams explicitly and never appends an
  assistant turn for them — a disconnected stream is not treated as success
  or failure of any task;
- exposes a cancel button (`AbortController`) while streaming.

## Security model

- Loopback-only binding is unchanged; the UI adds no listeners.
- `/v1/ui` now enforces the optional bearer token (`UiRequest.bearer_token`),
  matching `/v1/dispatch` and `/v1/stream`; `/v1/dispatch` and `/v1/stream`
  already enforced it. Regression tests: `tests/unit/test_api_ui_auth.py`.
- The token, when required, is entered in a dialog and kept in browser memory
  only — never stored in `localStorage`, never embedded in source.
- Sensitive session messages and sensitive memory records stay filtered by
  the backend (`PrivacyClass.SENSITIVE`); the UI cannot override this.
- No permissive CORS, no public-network exposure, no reverse-proxy changes;
  proxy deployments keep the documented responsibilities
  (`docs/REVERSE_PROXY_DEPLOYMENT.md`).

## Running

```bash
uv sync --extra dev
uv run pytest -q            # full suite (browser E2E skips without Playwright)
```

Start a loopback API + UI in a Python shell:

```python
from app.api import ApiConfig, ApiLifecycle, LocalApiService
from app.memory import MemoryStore
from app.persistence import EventStore
from app.research import ResearchStore
from app.tasks import TaskRepository
from app.ui import UiSessionStore, UiTransport

events = EventStore("data/events.jsonl")
service = LocalApiService(
    events=events,
    tasks=TaskRepository(events),
    memory=MemoryStore("data/memory.jsonl"),
    research=ResearchStore("data/research"),
)
lifecycle = ApiLifecycle(service, ApiConfig(), UiTransport(UiSessionStore("data/sessions.jsonl")))
host, port = lifecycle.start()   # binds 127.0.0.1; open http://127.0.0.1:<port>/
# ... later:
lifecycle.stop()
```

## Testing

- Unit/HTTP acceptance: `tests/unit/test_ui_*.py`,
  `tests/unit/test_api_dashboard_routes.py`, `tests/unit/test_api_ui_auth.py`,
  `tests/e2e/test_browser_lifecycle.py` (real loopback server, stdlib only).
- Structural asset acceptance: `tests/unit/test_ui_dashboard_assets.py` pins
  XSS-safe rendering, streaming wiring, contract coverage, i18n completeness.
- Real-browser E2E (`tests/browser/test_ui_playwright.py`) drives Chromium
  against the real server with a deterministic fake provider. It is skipped
  automatically when Playwright is unavailable, keeping the project's
  dependency-free core intact:

  ```bash
  # environment venv with playwright + chromium installed
  /home/z/.venv/bin/python -m pytest tests/browser -q
  ```

  Coverage: language/RTL switching and persistence, chat send + streaming +
  canonical persistence, stream cancellation, unavailable-stream honesty,
  sensitive-message filtering, rename/archive/reopen, tasks/memory/research
  rendering, tools/system posture, intervention acknowledge flow, server
  restart durability, narrow-viewport overflow (LTR and RTL), keyboard send,
  and visible focus.

## Known limitations

- Task execution through the chat box is not implemented; tasks are created
  and inspected through the canonical API routes, and the UI links messages
  to tasks by ID only when the caller supplies one.
- No pagination UI beyond bounded listing limits (server-side bounds apply).
- The dashboard is a served static asset set, not a bundled framework app;
  complex client-side state remains intentionally minimal.
- Live model-dependent features (analysis, planning, responses) still require
  a configured local `llama-server`; without one the UI shows honest
  unavailable/error states instead of simulated output.
