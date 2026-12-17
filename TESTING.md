# Testing

## Automated checks

Run from the repository root:

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run uv pip check --python .venv\Scripts\python.exe
uv lock --check
git diff --check
```

The suite uses injected HTTP/process transports and real temporary disk files for persistence. It does not need a running server and does not download models. Live checks are separate and must be run only against the user's existing local llama-server.

## Phase 2 coverage — 29 tests

- Structured log fields, context propagation, secret redaction, exception trace redaction, and bounded rotating backups.
- Event IDs, schema validation, append/reopen persistence, concurrent store instances, backup/restore, duplicate IDs, and historical preservation.
- Recovery of incomplete final JSONL tails and rejection of complete corrupt records.
- Valid/invalid task transitions, event generation, event-sourced reconstruction, optimistic stale-version rejection, and inconsistent-history rejection.
- Atomic checkpoint persistence, completed/pending step preservation, active-step recovery decisions, and prevention of assuming interrupted work succeeded.

## Phase 3 coverage — 48 focused/integration tests

- **Verification engine — 18 tests:** typed rule parsing; PASS/FAIL/INCONCLUSIVE/ERROR outcomes; file existence/content/hash checks; directory structure; injected process exit-code checks; JSON/TOML structured data; expected outputs; evidence/provenance; path boundaries; timeout and byte budgets; opt-in allowlisted subprocess behavior.
- **Recovery controller — 14 tests:** dry-run behavior; repeatable restart; pending resume; non-repeatable human reconciliation; missing/orphaned/corrupt checkpoints; event/checkpoint boundary mismatch; invalid task history; safe checkpoint scanning; canonical recovery attempt events.
- **Read-only tools — 14 tests:** discovery; typed contracts; bounded listing/reading; metadata; traversal/absolute/symlink containment; malformed/unknown/version-invalid calls; permission policy; timeout/output limits; redacted audit events.
- **Cross-subsystem integration — 2 tests:** verification and tool audit events share the canonical JSONL stream with task/correlation context; uncertain non-repeatable recovery remains non-automatic in dry-run mode.

The current integrated suite contains **77 tests**. All current tests passed during Phase 3 integration verification.

These are disk-backed tests using pytest temporary directories, not only in-memory mocks.

## Live runtime checks

```powershell
.\scripts\diagnostics.ps1
.\scripts\health-check.ps1
uv run python -m app "Reply with exactly READY"
```

A newly started llama-server can return HTTP 503 with `Loading model` while loading. This is a not-ready state, not a successful health result. Model selection remains configuration/discovery-driven; tests must not hardcode a model requirement.

## Current scope and gaps

Implemented and tested:

- local provider-neutral inference foundation;
- structured operational observability;
- append-only event store and task lifecycle/replay;
- persistent checkpoints and interruption decisions;
- deterministic verification engine;
- recovery reconciliation controller;
- canonical audited read-only tools.

Not yet implemented:

- bounded Agent Core, planner, and executor;
- end-to-end operation idempotency and process-level duplicate-execution prevention;
- semantic/episodic memory and retrieval indexes;
- research adapters;
- skill promotion and experience-based learning;
- local API/UI;
- performance benchmarks, process-crash stress, disk-full, and multi-process writer stress suites.
