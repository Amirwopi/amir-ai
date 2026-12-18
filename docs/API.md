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
| `memory.query` / `memory.inspect` | Memory retrieval and per-record inspection with redaction. |
| `research.objective.create` | Research objectives with trust-labeled storage. |
| `diagnostics` | Read-only injected diagnostics provider. |
| `models` | Model discovery through the injected provider boundary. |
| `configuration` | Redacted effective configuration. |
| `chat.stream` | Bounded SSE-style streaming through the injected stream provider. |
| `tools.list` / `tools.describe` / `tools.validate` | Read-only registry discovery and argument validation; never execution. |
| `autonomy.reconcile` / `autonomy.requeue` | Durable autonomy queue restart reconciliation and explicit requeue. |
| `system.restart_recovery` | Runs `RecoveryController.reconcile(dry_run=False)` over tasks and checkpoints, records canonical `task.recovery_attempted` events plus one `api.restart_recovery` audit event, and returns the typed report. Decisions stay conservative: auto-recoverable tasks are reported for explicit requeue (typically via the autonomy queue), uncertain tasks remain flagged for human reconciliation. Fails closed with 503 when no checkpoint store is configured. |

Background execution runs through the bounded task manager (`app.api.background.BackgroundTaskManager`) with queue limits, cooperative cancellation, shutdown, and canonical lifecycle audit events.
