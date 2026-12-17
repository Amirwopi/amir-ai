# Testing

## Automated checks

Run from the repository root:

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run uv pip check --python .venv\Scripts\python.exe
```

The unit suite uses an injected `httpx` transport, so it does not need a running server and does not download models. Live checks are separate and must be run only against the user's existing local llama-server.

## Live runtime checks

```powershell
.\scripts\health-check.ps1
$env:LLM_MODEL = 'qwen3.5-4b'
uv run python -m app "Reply with exactly READY"
```

A newly started llama-server can return HTTP 503 with `Loading model` while loading. This is a not-ready state, not a successful health result. In the observed local setup, readiness took approximately 23 seconds; this is an observation, not a performance guarantee.

## Scope and gaps

Covered now:

- settings validation
- model selection with one advertised model
- health and model discovery
- chat response parsing
- streaming text parsing
- bounded connection failure behavior
- context errors
- tool-call structural validation
- registry duplicate aliases and active selection

Not yet covered because the subsystems do not exist yet:

- task lifecycle/checkpoints
- memory durability/rebuild/backup
- permissioned tool execution
- verification/recovery
- research adapters
- skill promotion
- application API/UI
