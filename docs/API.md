# Phase 1 API

```python
from app.config import Settings
from app.inference import ChatMessage, LlamaCppProvider

settings = Settings(
    base_url="http://127.0.0.1:8080/v1",
    model="qwen3.5-4b",
)

async with LlamaCppProvider(settings) as provider:
    if not await provider.health():
        raise RuntimeError("llama-server is not ready")
    result = await provider.chat([
        ChatMessage(role="user", content="Say hello in one sentence."),
    ])
    print(result.content)
```

Streaming:

```python
async for chunk in provider.stream_chat(messages):
    print(chunk, end="", flush=True)
```

The public contract is `ModelProvider` in `app/inference/base.py`; orchestration should depend on that protocol rather than `LlamaCppProvider` directly.

## Local API service

`app.api.service.LocalApiService` exposes typed routes over the canonical repositories. The loopback transport (`app.api.transport.ApiLifecycle`) binds loopback addresses only, supports optional bearer auth, applies per-client rate limiting, and bounds concurrent connections (`ApiConfig.max_concurrent_connections`, honest 503s when saturated). API routes never invoke tools.

| Route | Purpose |
| --- | --- |
| `health` | Liveness probe. |
| `tasks.create` / `tasks.get` / `tasks.history` | Task lifecycle over `TaskRepository`. |
| `tasks.list` | Bounded newest-first task listing (`limit` 1–500, default 100) projected from canonical events, including `session_id`. |
| `memory.query` / `memory.inspect` | Memory retrieval and per-record inspection with redaction. |
| `research.objective.create` | Research objectives with trust-labeled storage. |
| `research.objectives.list` | Bounded newest-first objectives with source/evidence/citation counts. |
| `research.objective.detail` | One objective with bounded sources, evidence, citations, and runs. |
| `diagnostics` | Read-only injected diagnostics provider. |
| `models` | Model discovery through the injected provider boundary. |
| `configuration` | Redacted effective configuration. |
| `chat.stream` | Bounded SSE-style streaming through the injected stream provider. |
| `tools.list` / `tools.describe` / `tools.validate` | Read-only registry discovery and argument validation; never execution. |
| `autonomy.reconcile` / `autonomy.requeue` | Durable autonomy queue restart reconciliation and explicit requeue. |
| `system.restart_recovery` | Runs `RecoveryController.reconcile(dry_run=False)` over tasks and checkpoints, records canonical `task.recovery_attempted` events plus one `api.restart_recovery` audit event, and returns the typed report. Decisions stay conservative: auto-recoverable tasks are reported for explicit requeue (typically via the autonomy queue), uncertain tasks remain flagged for human reconciliation. Fails closed with 503 when no checkpoint store is configured. |
| `system.status` | Composed actual-state dashboard payload: bounded store health (`system_view`), enforced permission posture (`permission_view`), per-subsystem availability flags, global pause state (`None`/unavailable when not wired), active model info when a provider is configured, autonomy queue status counts, and intervention open/total counts. Unconfigured subsystems are reported as unavailable, never fabricated. |

Background execution runs through the bounded task manager (`app.api.background.BackgroundTaskManager`) with queue limits, cooperative cancellation, shutdown, and canonical lifecycle audit events.

## Local UI transport

`POST /v1/ui` serves the dashboard's durable session boundary (`app.ui.transport.UiTransport`) over the append-only `UiSessionStore`:

| Route | Purpose |
| --- | --- |
| `sessions.create` / `sessions.list` / `sessions.get` | Durable session lifecycle with privacy-filtered message projections. |
| `sessions.message` | Append a user/assistant/system message with optional `task_id` association and `privacy` classification. |
| `sessions.archive` / `sessions.rename` / `sessions.reopen` | Durable archive, rename (newest wins), and reopen events; archived sessions refuse appends until reopened. |

`/v1/ui` enforces the optional bearer token when `ApiConfig.bearer_token` is set (401 otherwise), matching `/v1/dispatch` and `/v1/stream`. The dashboard assets (`/`, `/app.css`, `/app.js`) are static and credential-free; see `docs/UI.md` for the full UI architecture, streaming behavior, and security model.
