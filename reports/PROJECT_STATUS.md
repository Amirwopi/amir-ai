# Amir AI — Project Status

**Status date:** 2026-12-17
**Repository:** `D:\amirwopi-ai`
**Branch:** `main`
**Last verified baseline before current work:** `11697d3c740332f9c2dcab7f4f7e95100b66f251`

## Overall maturity

Amir AI is an early-stage local-first agent foundation, not yet a complete autonomous agent. The application owns its persistence, task domain, verification boundary, recovery inspection, and read-only tool boundary independently of the local llama.cpp runtime. The inference runtime is replaceable and no cloud inference fallback is present.

## Completed phases

### Phase 1 — COMPLETE

Provider-neutral local llama-server integration, model discovery/registry, configuration validation, health and streaming behavior, bounded retries, capability metadata, Windows diagnostics, and tests are implemented and verified.

### Phase 2 — COMPLETE

Structured operational logs, secret redaction, diagnostics, append-only schema-versioned JSONL events, durable locking/fsync, tail recovery, corruption detection, backup/restore, task lifecycle projections, optimistic concurrency, and atomic checkpoints are implemented and verified. The released suite contained 29 passing tests.

## Current phase

### Phase 3 — CORE + EXECUTION HARDENING VERIFIED

Implemented and integrated:

- deterministic provider-independent verification;
- canonical verification evidence/provenance events;
- checkpoint/event recovery reconciliation;
- operation IDs, deterministic idempotency keys, and checkpoint metadata;
- canonical model-independent action contracts with idempotent tool replay protection;
- safe read-only filesystem tools with explicit roots and audit events;
- bounded explicit-plan executor integration with task transitions, checkpoints, verification, cancellation, and restart resume.

The current integrated suite contains **100 passing tests**. Multi-process JSONL writer stress and bounded replay benchmark coverage are verified; process-level timeout isolation, cross-process lease coordination, and broader hardening remain.

### Phase 4 — BOUNDED PROVIDER-DRIVEN EXECUTION SLICE VERIFIED

`app/agent/` now provides typed contracts, plan/DAG and policy validation, bounded budgets, explicit task submission, cooperative cancellation/pause, approval gating, checkpointed execution, step/final verification, persisted budget usage, checkpoint-backed ownership leases, verification/tool integration, operation identity, disk-backed restart replay prevention, capability-gated structured-JSON preparation, clarification continuation, and validated provider-driven execution. Model output remains unable to authorize actions directly; deeper timeout isolation and cross-process lease coordination remain.

## Implemented capabilities

- Local-only inference boundary through `app/inference`.
- Environment-backed configuration and model-neutral registry.
- Structured operational logging with context IDs and redaction.
- Append-only JSONL canonical event history; SQLite is not used.
- Explicit task state machine and event replay.
- Atomic checkpoint persistence and conservative interrupted-step decisions.
- Deterministic verification rules with typed outcomes, evidence, provenance, and budgets.
- Recovery reconciliation that escalates uncertain persistence/work boundaries.
- Versioned read-only tool contracts, permissions, limits, and canonical audit events.
- Bounded filesystem listing, metadata, and UTF-8 reads inside explicit roots.

## Partially implemented capabilities

- Recovery still reports decisions by default; Agent Core applies only the verified repeatable/pending path and returns a reconciliation-required result for uncertain work.
- Tool timeout enforcement uses a daemon thread and cooperative handler deadline; process isolation is future hardening.
- Memory foundation is implemented for canonical records, exact/metadata retrieval, bounded working memory, expiration, export redaction, tombstone deletion, inspection/correction history, and idempotent episodic projection from completed PASS-verified task histories; semantic/procedural consolidation remains.

## Missing subsystems

Persistent working/episodic memory, replaceable semantic embeddings/indexing, versioned procedural memory, explicit conflict-review state, evidence-based learning metrics, guarded versioned skill lifecycle, conservative DRAFT candidate generation, restart-safe usage analytics, provider-neutral research evidence storage, bounded local/project search, citation-backed contradiction review, dependency-free local API service routes, diagnostics/models/safe configuration endpoints, controlled loopback HTTP transport, bounded background task lifecycle, framework-independent bilingual/RTL UI projections, fail-closed autonomy policy evaluation, durable bounded autonomy queue reconciliation, proposal-only bounded adaptive replanning, bounded auditable API streaming, read-only tools discovery/validation routes, explicit API autonomy restart reconciliation/requeue, durable local UI session projections, typed UI transport/session routes, a dependency-free browser shell/static asset transport, deterministic bounded autonomy scheduling with deadline expiry, and durable multi-task coordination/isolation policy are implemented for the current scope; automatic replan execution, richer browser framework integration, web adapters, actual package installation and multi-platform offline validation, external plugin registry/publishing automation, general integration adapters, system-level reliability validation, live model-server/hardware profiling, and broader subsystem e2e coverage remain beyond the linked task/memory/research/UI lifecycle matrix; a process-isolated timeout/crash boundary, repository-grounded threat model/security regressions, explicit API exposure validation for reverse-proxy/multi-user/public profiles, deterministic release preflight with offline dependency checks, report-only JSONL migration validation, declarative plugin lifecycle boundary, non-executing plugin SDK/compatibility harness, canonical plugin integration authorization boundary, strengthened JSONL crash/backup/restore/stress coverage, typed filesystem permission and inference disconnect/timeout regression coverage, bounded core-path performance/resource budgets, injected inference/host profiling with explicit unavailable telemetry, loopback API restart e2e coverage, and browser session lifecycle e2e coverage are now implemented.

## Test and quality status

- Phase 2 release baseline: **29 passed**.
- Current integrated suite: **85 passed, 0 failed, 0 skipped**.
- `uv run ruff check app tests`: PASS.
- `uv run ruff format --check app tests`: PASS.
- `uv run uv pip check --python .venv\Scripts\python.exe`: PASS; 21 packages compatible.
- `uv lock --check`: PASS.
- `git diff --check`: PASS.
- New execution coverage includes Agent Core, cancellation, explicit plan validation, operation identity, idempotency replay, and disk-backed restart resume.

## Security status

No model files, credentials, `.env`, runtime data, or cloud inference dependency is part of the repository. Read-only tools enforce explicit roots, traversal/symlink containment, typed arguments, bounded output, and canonical audit records. Arbitrary model-generated shell execution remains prohibited. Known TOCTOU and daemon-thread limitations are documented rather than hidden.

## Known technical debt

1. Checkpoint and event writes are independently durable rather than one cross-file transaction.
2. Operation identity/idempotency currently covers the bounded explicit-plan executor; future action types need the same contract.
3. Event replay is linear and has no derived index or benchmark.
4. Provider-driven planning and broader recovery/ownership application remain incomplete.
5. Model registry persistence is not yet durable.
6. Process-level stress, crash-boundary, disk-failure, and performance tests are incomplete.
7. Later memory, learning, skills, research, API, and UI layers are not implemented.

## Current architecture

```text
local CLI / future local API
          |
app.agent.AgentCore + explicit planner + bounded executor
          |
TaskRepository + RecoveryController + VerificationEngine + ToolRegistry
          |
EventStore (canonical JSONL) + CheckpointStore + operational logs
          |
local llama-server adapter (replaceable inference runtime only)
```

Derived retrieval indexes and future memory stores must remain rebuildable from canonical application records.

## Recommended next actions

1. Add provider-driven structured analysis/planning with fail-closed validation.
2. Add lease ownership enforcement, deeper pause/resume boundaries, and process-isolated timeout handling.
3. Add process-level stress, crash-boundary, disk-failure, and replay benchmarks.
4. Proceed to persistent memory only after bounded execution and recovery application are further hardened.
