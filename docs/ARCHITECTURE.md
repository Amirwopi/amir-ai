# Amir AI Architecture

## Current scope — Phase 3 core

Phase 2 established application-owned observability, durable canonical events, task state projection, and restart-safe checkpoints. Phase 3 adds deterministic verification, recovery reconciliation, and a canonical audited read-only tool boundary. Planning, execution orchestration, memory retrieval, learning, and research remain future phases.

## Dependency direction

```text
CLI / future API
      |
TaskRepository + CheckpointStore
      |
EventStore / JsonlRecordStore     Operational logging / diagnostics
      |                                      |
append-only JSONL + atomic JSON files       llama-server health adapter
```

The task domain depends on the persistence abstraction, not on llama.cpp. The inference adapter remains isolated under `app/inference`.

## Operational logs vs. canonical events

- **Operational logs** (`app.observability.logging`) are structured JSON log lines for debugging and runtime operations. They include timestamp, severity, component, event name, task ID, and correlation ID. They are redacted and can be written to a rotating file.
- **Canonical task events** (`app.persistence.EventStore`) are append-only application records used to reconstruct state. They have IDs, schema versions, causation/correlation links, task/session identity, provenance, and structured payloads. Logging is not a substitute for event persistence.

## Event store

`EventStore` stores validated `EventRecord` envelopes in JSONL. Appends are serialized by an in-process lock plus a sidecar cross-process file lock. Records are flushed and `fsync`-ed before append returns. The implementation uses bounded-memory iteration.

Recovery behavior:

- A final unterminated JSON line is treated as an interrupted tail; reads preserve complete prior records and the next append repairs the tail before writing.
- A complete malformed line raises `CorruptEventError`; it is not silently discarded.
- Backup copies are written atomically.
- Restore validates every source record before replacing the canonical file.
- No SQLite database is used.

## Task state machine

`TaskRepository` writes `task.created`, `task.status_changed`, `task.plan_updated`, and checkpoint events. A `Task` projection is rebuilt by replaying the task's event stream after restart. Allowed transitions are explicit in `app.tasks.models.ALLOWED_TRANSITIONS`; invalid transitions produce no event. Optional expected versions provide optimistic concurrency protection, while repository mutations hold the event-store cross-process lock through read/validate/append.

States:

`CREATED -> ANALYZING -> PLANNING -> [AWAITING_APPROVAL | READY] -> RUNNING -> VERIFYING -> COMPLETED`

Failure, pause, recovery, cancellation, and `REQUIRES_RECONCILIATION` edges are explicitly constrained. The bounded Agent Core applies only safe repeatable/pending recovery decisions; uncertain work returns a reconciliation-required result. Terminal `COMPLETED` and `CANCELLED` states cannot transition further.

## Checkpoints

`CheckpointStore` stores one schema-validated JSON document per task using write-to-temporary-file, flush, `fsync`, and `os.replace`. A checkpoint records completed/pending steps, an active step, outputs, recovery notes, operation IDs, idempotency keys, and budget/ownership metadata. An active non-repeatable step yields `INSPECT_INTERRUPTED`; it is never assumed successful. An active repeatable step yields `RESTART_REPEATABLE`. Checkpoint writes also emit a canonical `task.checkpoint_recorded` event with boundary metadata.

## Verification engine

`app.verification.VerificationEngine` evaluates provider-independent typed rules without trusting model claims. It emits `VerificationResult` values with `PASS`, `FAIL`, `INCONCLUSIVE`, or `ERROR`, structured evidence, provenance, timing, and shared timeout/read budgets. Supported rules include file existence/content/hash, directory structure, structured JSON/TOML data, expected outputs, and injected process exit codes. Process execution is never implicit; an allowlisted `shell=False` runner must be explicitly injected.

When configured with an `EventStore`, each result emits a `task.verification_recorded` event. Verification imports persistence through a package-relative boundary and does not depend on task orchestration or llama.cpp.

## Recovery controller

`app.recovery.RecoveryController` inspects task event history and checkpoint documents together after restart. It detects missing, orphaned, corrupt, and mismatched records, invalid histories, and interrupted statuses. Repeatable work can be classified for restart; uncertain non-repeatable work requires human reconciliation. Dry-run is read-only. Non-dry-run reconciliation records `task.recovery_attempted` events but does not silently mutate task state or execute work.

## Canonical tools

`app.tools.ToolContract` and `ToolCallRequest` are model-independent action contracts with typed arguments/results/errors, versions, permissions, risk metadata, limits, and audit context. `ToolRegistry` validates discovery and invocation, rejects non-read-only contracts in the Phase 3 registry, enforces timeout/output limits, and records one canonical `tool.invocation` event per call. Built-in filesystem tools operate only under explicit allowed roots and provide bounded directory listing, metadata, and UTF-8 reads. Raw results are returned to the caller but audit payloads retain only result keys and redacted arguments.

## Current limitations

- The event store currently uses one JSONL stream and scans it for task projection; indexing and compaction are future measured optimizations.
- Checkpoint save and event append are durable independently, not one cross-file transaction; recovery detects the boundary and escalates rather than auto-repairing it.
- The bounded executor prevents duplicate successful logical operations using canonical history/checkpoint identity, but broader action types and process-level crash injection remain future work.
- Provider-driven intent analysis/planning is not yet implemented; explicit plans are validated fail-closed.
- Filesystem path resolution has a local TOCTOU window on Windows between containment checking and open; process isolation is not claimed.
- A timed-out third-party tool handler can remain in a daemon thread if it ignores the cooperative deadline.
- File locking is designed for local Windows/POSIX filesystems, not network filesystems.
- Persistent memory, learning, research, API, UI, advanced autonomy, and plugin ecosystem remain future phases.
