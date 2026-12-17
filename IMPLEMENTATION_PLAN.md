# Amir AI Implementation Plan

## Current phase: Phase 3 — reliable execution foundation

The repository began as a memory-bank scaffold and now has a tested local inference boundary, durable task persistence, deterministic verification, recovery reconciliation, and a permissioned read-only tool boundary. Each phase remains small enough to verify on disk before adding autonomous behavior.

### Phase 1 — COMPLETE

- Validated environment-backed configuration.
- Provider-neutral inference contracts and local llama-server adapter.
- Health/model discovery, capability profiles, SSE, bounded retries, and explicit errors.
- Model registry with local GGUF validation.
- Windows diagnostics without model download or server launch.

### Phase 2 — COMPLETE

- Structured operational logs with contextual IDs, JSON formatting, redaction, and rotating files.
- Read-only inference diagnostics and Windows diagnostics command.
- Append-only, schema-versioned JSONL event records with fsync, sidecar locking, tail recovery, backup, restore, and bounded iteration.
- Typed task states, explicit transition rules, event-sourced reconstruction, optimistic versions, and persisted-history validation.
- Atomic task checkpoints with pending/completed/active step state and conservative resume decisions.
- Disk-backed reliability tests; released suite contained 29 passing tests.

### Phase 3 — CORE IMPLEMENTATION COMPLETE, HARDENING REMAINS

Implemented and tested:

- Provider-independent deterministic verification contracts and rules.
- Verification evidence, provenance, result statuses, timeout/read budgets, and canonical verification events.
- Recovery controller for task/checkpoint reconciliation, dry-run inspection, boundary mismatch detection, and conservative recovery actions.
- Canonical versioned action/tool contracts, typed validation, read-only policy enforcement, timeout/output bounds, and audit events.
- Safe read-only filesystem tools with explicit roots, traversal/symlink containment, bounded listing, metadata, and UTF-8 reads.
- Disk-backed focused and cross-subsystem tests; integrated suite contains 77 passing tests.

Remaining Phase 3 hardening:

- Add operation IDs and idempotency keys across execution boundaries.
- Define and test every event/checkpoint write ordering and crash boundary.
- Add process-level multi-writer, crash, disk-failure, and replay/performance tests.
- Integrate verification/tool outcomes into a bounded executor; this is the next phase rather than a Phase 3 placeholder.

### Next implementation order

1. Add operation identity/idempotency and formal consistency rules.
2. Build the bounded Agent Core, planner, execution controller, and executor.
3. Integrate verification evidence, recovery decisions, and tool audit events into step completion.
4. Add working/episodic memory repositories and rebuildable retrieval indexes.
5. Add semantic/procedural memory and evaluated retrieval.
6. Add experience evaluation and candidate skill lifecycle.
7. Add optional research adapters, local API, and UI only after the core is testable.

## Explicit non-goals

- No cloud LLM fallback.
- No automatic model download.
- No model-weight training claim.
- No unrestricted shell/filesystem tools.
- No SQLite primary event or memory store.
- No claim that model native tool calling is available until runtime/model capability is verified.
- No LangGraph or other orchestration framework without demonstrated benefit.
