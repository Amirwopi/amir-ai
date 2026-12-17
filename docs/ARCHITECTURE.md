# Amir AI Architecture

## Phase 2 scope

Phase 2 adds application-owned observability, durable canonical events, task state projection, and restart-safe checkpoints. It does not yet implement planning, tools, memory retrieval, learning, or research.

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

Failure, pause, recovery, and cancellation edges are explicitly constrained. Terminal `COMPLETED` and `CANCELLED` states cannot transition further.

## Checkpoints

`CheckpointStore` stores one schema-validated JSON document per task using write-to-temporary-file, flush, `fsync`, and `os.replace`. A checkpoint records completed/pending steps, an active step, outputs, and recovery notes. An active non-repeatable step yields `INSPECT_INTERRUPTED`; it is never assumed successful. An active repeatable step yields `RESTART_REPEATABLE`. Checkpoint writes also emit a canonical `task.checkpoint_recorded` event.

## Phase 2 limitations

- The event store currently uses one JSONL stream and scans it for task projection; indexing and compaction are future measured optimizations.
- TaskRepository reconstruction is deterministic but does not yet persist a materialized task snapshot.
- Checkpoint save and event append are durable independently, not one cross-file transaction; recovery logic must tolerate an event/checkpoint boundary and inspect both records.
- File locking is designed for local Windows/POSIX filesystems, not network filesystems.
- No autonomous executor exists yet, so duplicate non-repeatable tool execution is prevented by checkpoint policy/API design rather than a full execution engine.
