# Amir AI Implementation Plan

## Current phase: Phase 2 — observability and durable task foundation

The repository began as a memory-bank scaffold and now has a tested local inference boundary plus application-owned persistence primitives. Each phase is kept small enough to verify on disk before adding autonomous behavior.

### Phase 1 completed

- Validated environment-backed configuration.
- Provider-neutral inference contracts and local llama-server adapter.
- Health/model discovery, capability profiles, SSE, bounded retries, and explicit errors.
- Model registry with local GGUF validation.
- Windows diagnostics without model download or server launch.

### Phase 2 completed/in progress

- Structured operational logs with contextual IDs, JSON formatting, redaction, and rotating files.
- Read-only inference diagnostics and Windows diagnostics command.
- Append-only, schema-versioned JSONL event records with fsync, sidecar locking, tail recovery, backup, restore, and bounded iteration.
- Typed task states and explicit transition rules.
- Event-sourced task projection reconstruction after restart.
- Optimistic version checks and cross-process event-store locking for compound task mutations.
- Atomic task checkpoints with pending/completed/active step state and conservative resume decisions.
- Disk-backed reliability tests.

### Next implementation order

1. Add a task manager facade and a formal checkpoint/event recovery controller.
2. Add deterministic verification interfaces before any autonomous tool execution.
3. Add a small read-only tool registry, canonical action schemas, permission checks, and audit events.
4. Add working/episodic memory repositories and rebuildable retrieval indexes.
5. Add bounded planner/executor/recovery orchestration.
6. Add experience evaluation and candidate skill lifecycle.
7. Add optional research adapters and local API/UI only after the core is testable.

## Explicit non-goals

- No cloud LLM fallback.
- No automatic model download.
- No model-weight training.
- No unrestricted shell/filesystem tools.
- No SQLite primary event or memory store.
- No claim that model native tool calling is available until runtime/model capability is verified.
- No LangGraph or other orchestration framework without demonstrated benefit.
