# Testing

## Automated checks

Run from the repository root:

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run uv pip check --python .venv\Scripts\python.exe
```

The suite uses injected HTTP transports for inference and real temporary disk files for persistence. It does not need a running server and does not download models. Live checks are separate and must be run only against the user's existing local llama-server.

## Phase 2 coverage

The tests cover:

- Structured log fields, context propagation, secret redaction, and bounded rotating backups.
- Event IDs, schema validation, append/reopen persistence, concurrent store instances, backup/restore, and historical preservation.
- Recovery of an incomplete final JSONL tail and rejection of complete corrupt records.
- Valid and invalid task transitions, event generation, event-sourced reconstruction after reopening, and optimistic stale-version rejection.
- Atomic checkpoint persistence, completed/pending step preservation, active-step recovery decisions, prevention of assuming interrupted work succeeded, and rejection of inconsistent persisted task transitions.

The latest Phase 2 suite contains **29 tests**.

These are disk-backed tests using pytest temporary directories, not only in-memory mocks.

## Live runtime checks

```powershell
.\scripts\diagnostics.ps1
.\scripts\health-check.ps1
$env:LLM_MODEL = 'qwen3.5-4b'
uv run python -m app "Reply with exactly READY"
```

A newly started llama-server can return HTTP 503 with `Loading model` while loading. This is a not-ready state, not a successful health result. In the observed local setup, readiness took approximately 23 seconds; this is an observation, not a performance guarantee.

## Current scope and gaps

Implemented in Phase 2:

- structured operational observability
- diagnostics
- append-only event store
- task lifecycle and replay
- persistent checkpoints and interruption decisions

Not yet implemented:

- task planner/executor/recovery controller
- semantic/episodic memory and retrieval indexes
- permissioned tool execution
- deterministic post-action verification engine
- research adapters
- skill promotion and learning
- application API/UI
