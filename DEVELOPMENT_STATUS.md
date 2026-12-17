# Development Status

## Current phase

**Phase 3 — reliable execution foundation: core verification, recovery reconciliation, and read-only tools implemented; hardening and executor integration remain.**

## Released baseline

- Phase 1 release baseline: `1e63287`; local llama-server foundation verified with **12 passed** before Phase 2.
- Phase 2 implementation: `885882f`; final release state: `a17ab188dc3384600baaa809f721ba4fd7ce9a50`.
- Phase 2 suite: **29 passed**.
- Repository uses Python 3.11 through uv, Pydantic v2, httpx, pytest, and Ruff.
- Existing local runtime remains external at `D:\local-model\llama.cpp`; no model files were changed.
- No SQLite, cloud LLM, 9router, or external inference fallback was introduced.

## Implemented in Phase 2 — COMPLETE

- Structured JSON operational logging with context IDs, recursive secret redaction, exception preservation, console output, and rotating files.
- Read-only local inference diagnostics and Windows diagnostics script.
- Schema-validated append-only JSONL event records with IDs, timestamps, schema versions, correlation/causation, task/session IDs, provenance, fsync, locking, bounded iteration, tail recovery, corruption detection, backup, and restore.
- Typed task lifecycle states, explicit transitions, event-sourced replay, optimistic concurrency, and persisted-history validation.
- Atomic per-task checkpoints preserving active/completed/pending state and conservative interrupted-operation decisions.

## Implemented in Phase 3 — TESTED, core scope

- `app/verification/`: provider-independent typed verification contracts and deterministic rules for file existence, content, hashes, directory structure, injected process exit codes, JSON/TOML structure, and expected outputs.
- Verification statuses are `PASS`, `FAIL`, `INCONCLUSIVE`, and `ERROR`; results carry evidence, provenance, timing, and bounded timeout/read budgets.
- Verification never spawns a process unless an explicit runner is injected; subprocess execution is opt-in and allowlisted with `shell=False`.
- Verification results can be recorded as `task.verification_recorded` canonical events with task/correlation/session context.
- `app/recovery/`: dry-run recovery reconciliation between task event history and checkpoint documents; detects missing/orphaned/corrupt checkpoints, boundary mismatches, invalid history, and interrupted tasks.
- Recovery distinguishes repeatable restart/resume from uncertain non-repeatable work requiring human reconciliation and records non-dry-run recovery attempts as canonical events.
- `app/tools/`: model-independent versioned tool contracts, typed arguments/results/errors, permissions/risk metadata, registry discovery/validation, timeout/output bounds, and canonical invocation audit events.
- Safe read-only filesystem tools for bounded directory listing, metadata, and UTF-8 file reading with explicit allowed roots, traversal checks, and symlink containment checks.
- Phase 3 focused and integration tests use temporary disk storage and preserve the local-first architecture.

## Verification

- Current integrated suite: **77 passed**.
- `uv run ruff check .`: passed.
- `uv run ruff format --check .`: passed.
- `uv pip check --python .venv\Scripts\python.exe`: passed for all 21 installed packages.
- `uv lock --check`: passed.
- `git diff --check`: passed before release staging.
- Phase 3 focused evidence: verification 18, recovery 14, tools 14, integration 2; all passed.

## Architectural decisions

- Canonical events remain separate from operational logs and are stored in JSONL, not SQLite.
- Verification is provider-independent and does not trust model-generated success claims.
- Recovery inspects both canonical task history and checkpoint documents and does not mutate task status automatically.
- Read-only tools require canonical contracts and explicit filesystem roots; model tool-call syntax is not authorization.
- Tool audit events retain metadata and redacted arguments but do not store raw tool result payloads.
- The inference adapter remains isolated under `app/inference`; Phase 3 does not depend on a particular model.

## Known limitations and risks

- Checkpoint and checkpoint-event writes remain independently durable rather than one cross-file transaction; recovery detects boundary mismatches and escalates them.
- Operation IDs/idempotency keys are not yet integrated across a future executor boundary.
- Recovery records decisions but does not mutate task status or execute recovery; a bounded executor/recovery application layer is still needed.
- Event replay is linear; indexing/compaction and performance benchmarks are future work.
- No full process-level multi-writer stress suite, disk-full simulation, or performance benchmark exists yet.
- Filesystem tools have an unavoidable local TOCTOU window between safe resolution and open on Windows; this is documented in the Phase 3 report.
- Timed-out third-party tool handlers run in daemon threads if they ignore the cooperative deadline; future execution isolation may require process boundaries.
- No planner, executor, persistent memory, learning, skills, research engine, local API, or UI is implemented.

## Next concrete actions

1. Add operation IDs/idempotency keys and explicit event/checkpoint consistency rules.
2. Build the Phase 4 bounded Agent Core, planner, and executor around these verified boundaries.
3. Integrate verification evidence and tool audit outcomes into executor step completion.
4. Add process-level stress, crash-boundary, disk-failure, and replay benchmarks.
5. Keep `TODO.md`, `reports/PROJECT_STATUS.md`, and phase reports synchronized with tested reality.
