# Amir AI Implementation Plan

## Current phase: Phase 1 — independent foundation

The repository started as a memory-bank scaffold. The current implementation is a deliberately small, tested inference boundary, not the complete autonomous system.

### Completed

- Validated environment-backed configuration.
- Provider-neutral chat/message/result contracts.
- Local llama-server HTTP/SSE adapter.
- Health and advertised-model checks.
- Explicit model metadata and capability profiles.
- Application-owned in-memory model registry with local GGUF validation.
- Bounded transport retry for non-streaming requests.
- Explicit provider errors and strict tool-call parsing.
- Windows setup and diagnostics without model download or server launch.

### Next implementation order

1. Add structured logging and a diagnostics result model.
2. Add versioned append-only event records and atomic JSONL event storage.
3. Add task records and a finite-state task lifecycle with checkpoint persistence.
4. Add a deterministic verification interface before any autonomous tool execution.
5. Add a small read-only tool registry and permission model.
6. Add working/episodic memory repositories and rebuildable retrieval indexes.
7. Add planner/executor/recovery orchestration with strict budgets.
8. Add experience evaluation and candidate skill lifecycle.
9. Add optional research adapters and local API/UI only after the core is testable.

## Explicit non-goals for this phase

- No cloud LLM fallback.
- No automatic model download.
- No model-weight training.
- No unrestricted shell/filesystem tools.
- No SQLite primary memory store.
- No claim that model native tool calling is available until runtime/model capability is verified.
- No LangGraph or other orchestration framework without a demonstrated benefit.
