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

## Phase 3 and bounded Phase 4 coverage — 56 focused/integration tests

- **Verification engine — 18 tests:** typed rule parsing; PASS/FAIL/INCONCLUSIVE/ERROR outcomes; file existence/content/hash checks; directory structure; injected process exit-code checks; JSON/TOML structured data; expected outputs; evidence/provenance; path boundaries; timeout and byte budgets; opt-in allowlisted subprocess behavior.
- **Recovery controller — 14 tests:** dry-run behavior; repeatable restart; pending resume; non-repeatable human reconciliation; missing/orphaned/corrupt checkpoints; event/checkpoint boundary mismatch; invalid task history; safe checkpoint scanning; canonical recovery attempt events.
- **Read-only tools — 14 tests:** discovery; typed contracts; bounded listing/reading; metadata; traversal/absolute/symlink containment; malformed/unknown/version-invalid calls; permission policy; timeout/output limits; redacted audit events.
- **Cross-subsystem integration — 2 tests:** verification and tool audit events share the canonical JSONL stream with task/correlation context; uncertain non-repeatable recovery remains non-automatic in dry-run mode.
- **Bounded execution and preparation — 17 tests:** explicit plan/DAG validation, read-only execution, budgets, cancellation, approval gating, final verification, persisted budgets, ownership lease enforcement, operation identity, idempotency replay, disk-backed restart resume, capability-gated analysis, clarification continuation, structured provider plan validation, and validated provider-driven execution.

The current integrated suite contains **222 tests**. All current tests pass. Real-browser validation additionally exercised locale switching, RTL metadata, session creation, detail/back navigation, and clean console behavior through the loopback transport. The working-memory projection now has deterministic append-order tie-breaking when writes share a timestamp. The exact test count includes the original Phase 1/2 and Phase 3 suites, bounded execution/identity regressions, stress/benchmark regressions, memory foundation/episodic/correction/semantic/procedural/conflict regressions, learning evidence/metric regressions, skill lifecycle/rollback/candidate/analytics regressions, research storage/local-search/summary-conflict regressions, API service validation/auth/rate-limit/audit/diagnostic/configuration/tools-discovery regressions, loopback transport lifecycle regressions, bounded streaming/cancellation/audit regressions, background queue/cancellation/shutdown regressions, UI projection regressions, autonomy policy regressions, durable queue/restart reconciliation regressions, and bounded replanning regressions.

These are disk-backed tests using pytest temporary directories, not only in-memory mocks. Filesystem permission coverage uses real Windows temporary roots and verifies outside-root denial without mutating ACLs or file contents. Async inference coverage exercises the real provider request/response boundary through an injected transport, without network access or model-server startup. Plugin bundle coverage verifies deterministic byte-identical ZIP publishing, safe archive paths, overwrite protection, digest metadata, and manifest-only round-trip verification. The release smoke validator performs a real current-host Windows wheel build, isolated offline install, and import check.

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
- canonical audited read-only tools;
- bounded explicit-plan Agent Core, planner validation, executor, cancellation, and restart-safe idempotency.

Not yet implemented:

- provider-driven intent analysis and planning;
- process-level duplicate-execution stress and replay benchmarks;
- procedural memory consolidation, semantic evaluation, and production-scale derived retrieval indexes;
- research adapters;
- skill promotion and experience-based learning;
- local API/UI;
- process-isolated timeout, crash-boundary/disk-full, cross-process lease, and large-history performance suites.
