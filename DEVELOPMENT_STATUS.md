# Development Status

## Current phase

**Phase 2 — structured observability, durable events, task state, and checkpoints complete.**

## Baseline audit

- Before Phase 2, the repository was clean on `main` at commit `1e63287`; baseline was **12 passed**, Ruff passed, format check passed, and dependency check passed.
- Repository uses Python 3.11 through uv, Pydantic v2, httpx, pytest, and Ruff.
- Existing local runtime remains external at `D:\local-model\llama.cpp`; no model files were changed.
- No SQLite, cloud LLM, 9router, or external inference fallback was introduced.

## Implemented in Phase 2

- `app/observability/logging.py`: structured JSON operational logging with timestamp, severity, component, event name, task/correlation IDs, exception preservation, recursive secret redaction, context propagation, console output, and rotating file handler.
- `app/observability/diagnostics.py`: deterministic inference diagnostic result with `ready`, `loading`, `inference_failed`, and configuration-oriented status categories; diagnostics never launch or modify llama-server.
- `scripts/diagnostics.ps1`: read-only Windows health/model metadata command.
- `app/persistence/jsonl.py`: schema-validated append-only JSONL records, unique event IDs, schema version, provenance, correlation/causation/task/session IDs, fsync, sidecar cross-process locking, bounded iteration, incomplete-tail recovery, complete-corruption detection, atomic backup, and validated restore.
- `app/tasks/models.py`: typed task, task error, lifecycle states, and explicit allowed transitions.
- `app/tasks/repository.py`: task creation, transition and plan events, event-sourced projection reconstruction, invalid-transition rejection, optimistic version checks, and compound mutation locking.
- `app/tasks/checkpoints.py`: atomic per-task JSON checkpoints preserving pending/completed/active steps and recovery notes; interrupted non-repeatable work requires inspection, while repeatable work may restart; checkpoint events are canonical.
- Tests in `tests/unit/`: real temporary-disk persistence, restart/replay, corruption handling, backup/restore, concurrent store instances, task transitions, stale versions, checkpoints, log redaction/context/rotation, plus all Phase 1 tests.

## Verification

- Baseline before changes: **12 passed**.
- Current Phase 2 suite: **29 passed**.
- Ruff check: passed.
- Ruff format check: passed.
- `uv pip check`: passed for all 21 installed packages.
- `uv run python -m compileall -q app`: passed.
- Live llama-server behavior remains unchanged and was verified in Phase 1: server can return 503 while loading, then `/health`/`/v1/models`/real completion succeed after readiness.

## Architectural decisions

- Canonical events are separate from operational logs.
- JSONL is canonical for event history; no SQLite primary store.
- Task state is reconstructed from events rather than trusted mutable snapshots.
- Checkpoints are separate atomic documents because they contain resumable execution state and must conservatively distinguish pending, completed, and interrupted work.
- A corrupted complete record is surfaced; only an incomplete final tail is recoverable automatically.
- No autonomous tools or planner were added before permissions and verification exist.

## Known limitations and risks

- Event replay currently scans one JSONL stream; measured indexing/compaction is future work.
- Checkpoint and checkpoint-event writes are durable independently, not one cross-file transaction; recovery must inspect both.
- File locks target local Windows/POSIX filesystems, not network shares.
- There is no task manager/executor yet, so actual operation deduplication is represented by checkpoint policy rather than enforced in a tool runner.
- Diagnostics currently classify any non-ready health result conservatively as loading/unavailable; richer HTTP reason mapping can be added later.
- No user data, model files, secrets, or cloud credentials were added to the repository.

## Next concrete actions

1. Add a recovery controller that reconciles task events and checkpoints after restart.
2. Add deterministic verification contracts.
3. Add a read-only permissioned tool registry and audit event integration.
