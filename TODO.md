# Amir AI — Master Engineering Roadmap

**Repository:** `D:\amirwopi-ai`
**GitHub:** `Amirwopi/amir-ai`
**Primary branch:** `main`
**Architecture:** independent, local-first, model-agnostic agent
**Inference runtime:** local `llama.cpp` / `llama-server` only
**Platform priority:** Windows

Checkbox meanings:

- `[x]` IMPLEMENTED, TESTED AND VERIFIED
- `[~]` PARTIALLY IMPLEMENTED or IN PROGRESS
- `[ ]` NOT IMPLEMENTED
- `[!]` BLOCKED
- `[?]` REQUIRES INVESTIGATION

## Current completion summary

- Phase 1 — **COMPLETE** (`1e63287` baseline; local inference foundation verified).
- Phase 2 — **COMPLETE** (`885882f` implementation, final release state `a17ab18`; 29 tests passed).
- Phase 3 — **CORE + EXECUTION HARDENING VERIFIED**; persistence stress and bounded replay benchmark verified; systematic crash injection at every write boundary remains.
- Phase 4 — **IN PROGRESS**: bounded explicit-plan Agent Core, fail-closed provider preparation, approval gating, final verification, persisted budgets, clarification continuation, and provider-driven execution are implemented and tested. Cross-process atomic checkpoint claiming and lease-fenced writes are implemented and committed (`b9219ca`); broader crash, stale-worker and cancellation-boundary validation remains.
- Phases 5–14 — **IN PROGRESS**: substantial tested subsystem foundations exist for memory, learning evidence and evidence-gated procedure promotion/rollback, skills, local research, API/UI, autonomy, reliability/release hardening, and declarative plugins. End-to-end integration and acceptance remain incomplete; see `reports/CONTINUATION_AUDIT.md`.
- Latest verification on 2026-12-18: `uv run pytest -q` — **239 passed**; Ruff, formatting, dependency check, lock check, and diff check passed.

## Non-negotiable architecture

- `llama-server` is only the replaceable local inference runtime.
- Amir AI owns orchestration, tasks, planning, execution, verification, recovery, tools, permissions, memory, learning, skills, research, API, and UI.
- No mandatory cloud inference provider and no automatic cloud fallback.
- No hardcoded model or Qwen dependency.
- JSONL remains the canonical append-only event history; SQLite is not the primary store.
- Derived indexes must be rebuildable from canonical records.
- Model-generated actions are never authorization; tools require canonical schemas, permissions, validation, limits, audit events, and verification.
- Learning means measurable changes to application strategies/procedures, not automatic neural-weight modification.

## Phase 1 — Local inference foundation — COMPLETE

- [x] Provider-neutral inference abstraction.
- [x] Local llama-server HTTP integration.
- [x] Health checks and model discovery.
- [x] Model metadata and capability profiles.
- [x] Chat completion and streaming.
- [x] Timeout, bounded retry, context, and request error handling.
- [x] Structural tool-call parsing without execution authorization.
- [x] Model registry and configuration validation.
- [x] Windows setup and diagnostics scripts.
- [x] Unit tests, architecture/configuration/security/testing documentation.
- [x] Real local inference verification against the existing runtime.

## Phase 2 — Durable task foundation — COMPLETE

- [x] Structured JSON operational logging and secret redaction.
- [x] Runtime diagnostics.
- [x] Append-only schema-validated JSONL event store.
- [x] Unique IDs, correlation/causation, task/session IDs, provenance, fsync.
- [x] Windows/POSIX locking, concurrent append protection, tail recovery.
- [x] Complete-corruption detection, backup, and restore.
- [x] Typed task domain and explicit lifecycle state machine.
- [x] Event-sourced reconstruction and optimistic concurrency.
- [x] Atomic checkpoints with active/completed/pending state.
- [x] Conservative interrupted-operation decisions.
- [x] Disk-backed tests for persistence, corruption, recovery, concurrency, redaction, and rotation.
- [x] Release report and remote verification.

## Phase 3 — Reliable execution foundation — CORE + EXECUTION HARDENING VERIFIED

### Verification engine

- [x] Provider-independent `VerificationResult` and evidence contracts.
- [x] Rule contracts and deterministic rule execution.
- [x] File existence/content/hash checks.
- [x] Directory structure checks.
- [x] Injected process/exit-code checks without arbitrary command execution.
- [x] Structured-data and expected-output validation.
- [x] Timeout/budget handling, provenance, and evidence retention.
- [x] Verification history integration with task state and canonical events.
- [x] Independent verification integration into the bounded explicit-plan executor.

### Recovery controller

- [x] Recovery reconciliation model and controller.
- [x] Restart loading of task history and checkpoints.
- [x] Missing/orphaned checkpoint detection.
- [x] Event/checkpoint boundary mismatch detection.
- [x] Interrupted repeatable vs uncertain non-repeatable decisions.
- [x] Dry-run recovery simulation.
- [x] Recovery-attempt event recording.
- [x] Explicit `REQUIRES_RECONCILIATION` task lifecycle state and bounded Agent Core handoff.
- [x] End-to-end duplicate-execution prevention for successful logical operations.

### Persistence consistency

- [x] Formal event/checkpoint consistency rules documented in code.
- [x] Operation IDs and idempotency keys across execution boundaries.
- [x] Disk-backed recovery/restart regression coverage for durable operation identity.
- [x] Multi-process writer stress tests for canonical JSONL append locking.
- [x] Bounded replay/performance benchmark with reproducible bounded workload.

### Canonical actions and read-only tools

- [x] Model-independent versioned action/tool contracts.
- [x] Typed arguments, outputs, errors, timeouts, cancellation, permissions, and risk.
- [x] Registry discovery and validation.
- [x] Explicit allowed-root read-only filesystem tools.
- [x] Path traversal/symlink containment and output limits.
- [x] Audit events for successful and failed invocation.
- [x] Deterministic post-action verification integration in bounded execution.
- [x] Full Phase 3 integration/acceptance suite for implemented scope.

### Phase 3 acceptance criteria

- [x] Verification contracts work through focused and cross-subsystem integration tests.
- [x] Recovery detects restart-time interruption and persistence boundaries through disk-backed tests.
- [x] Non-repeatable interrupted work is classified for human reconciliation and never blindly repeated by the controller.
- [x] Canonical tool contracts are independent of LLM format.
- [x] Read-only tools enforce explicit permissions and roots in tested cases.
- [x] Every tool invocation emits a canonical audit event in tested cases.
- [x] Existing Phase 1/2 behavior remains compatible.
- [x] Operation idempotency, bounded executor integration, persistence stress, and bounded replay acceptance for the implemented scope.

## Phase 4 — Agent Core, Planner, and Executor — IN PROGRESS

- [x] Explicit task submission and bounded Agent Core lifecycle.
- [~] Ownership, cancellation, pause/resume, timeout, and budgets; cooperative controls, approval gating, final verification, persisted budgets, clarification continuation, and a process-isolated timeout/crash boundary are implemented. Atomic cross-process checkpoint claim and owner/lease-ID/expiry-fenced checkpoint writes are committed (`b9219ca`), with process race and stale-lease regression tests; task-event/checkpoint transactions and live stale-worker/crash races remain.
- [x] Fail-closed provider capability analysis and structured JSON planning preparation.
- [x] Structured explicit planner validation with versioned plans, permissions, and dependencies.
- [x] Bounded explicit-plan executor with checkpoints, tools, verification, idempotency, cancellation, restart resume, final verification, budget persistence, and ownership checks.
- [~] Cross-process lease fencing: atomic claim and fenced checkpoint persistence implemented and committed (`b9219ca`); stale worker activity during tool execution and process-crash/recovery cases still need stress coverage.
- [x] Execution policy for read-only permissions, risk, plan bounds, and approval requirements.
- [x] Clarification continuation and end-to-end provider execution through validated structured plans.

## Phase 5 — Persistent memory foundation — IN PROGRESS

- [x] Unified canonical memory interface, schemas, provenance, confidence, retention, privacy, and append-only deletion events.
- [x] Restart-safe bounded working memory and deterministic context compaction.
- [x] Structured episodic memory derived idempotently from completed, PASS-verified task histories with source attribution.
- [x] Exact and metadata retrieval with deterministic relevance scoring and attribution.
- [x] User/session memory scoping, expiration, export redaction, deletion, inspection, and auditable correction workflows.

## Phase 6 — Semantic and procedural memory — IN PROGRESS

- [x] Replaceable local embedding abstraction with dependency-free deterministic baseline.
- [x] Rebuildable/incremental semantic index with metadata/kind filtering and restart persistence; evaluation remains.
- [x] Versioned procedures with explicit preconditions, expected outcomes, known failures, verification references, and guarded lifecycle promotion.
- [x] Evidence-linked procedural revisions, deterministic conflict detection, and explicit human-review state without automatic resolution.

## Phase 7 — Experience-based learning — IN PROGRESS

- [x] Collect typed learning evidence for outcomes, efficiency, failures, recovery, source events, and explicit feedback.
- [x] Define deterministic evaluation metrics and regression detection reports without automatic behavior changes.
- [~] Improve planning/tool/recovery/retrieval strategies from evidence: `app/learning/strategy.py` derives deterministic, idempotent, advisory proposals from recorded evidence and requires a single explicit named-reviewer decision; applying an approved strategy to the live planner/tool/recovery/retrieval runtime remains.
- [x] Version, validate, promote, and roll back learned procedures safely: `app/learning/promotion.py` gates activation on preconditions, expected outcomes, verification references, source-attributed evidence, sample size, no regression, and a named reviewer for detected conflicts; `ProcedureStore.rollback` appends a new revision restoring a previously verified ACTIVE revision without rewriting history.
- [x] Explicitly avoid claims of automatic neural-weight modification; learning is limited to application-owned evidence, metrics, and guarded procedure/skill lifecycle state (no neural-weight training).

## Phase 8 — Skill engine and lifecycle — IN PROGRESS

- [x] Skill contracts, metadata, capabilities, permissions, dependencies, provenance, and test references.
- [x] Candidate skill creation from repeated successful, source-verified patterns; candidates remain DRAFT and require explicit review.
- [x] Unit/restart/lifecycle/rollback regression tests for the implemented scope.
- [x] DRAFT, TESTING, REVIEW_REQUIRED, APPROVED, ACTIVE, DEPRECATED, REJECTED, ROLLBACK lifecycle.
- [x] Version history, guarded promotion policy, rollback, and restart-safe usage analytics.

## Phase 9 — Research engine — IN PROGRESS

- [x] Research objectives, source/evidence/citation contracts, freshness, trust, and provenance-preserving JSONL storage.
- [x] Bounded local/project search adapter with explicit roots; isolated web adapters remain optional and unimplemented.
- [x] Evidence-backed citation summaries with deterministic contradiction detection and explicit review state.
- [x] Untrusted-content labeling and source-count/content-size/orphan-link controls; network/download/prompt-injection isolation remains.

## Phase 10 — Local API/service layer — IN PROGRESS

- [~] Dependency-free local API service boundary with health, tasks/history, memory, research objective, diagnostics, models, safe configuration, bounded streaming, read-only tools discovery/validation, and explicit autonomy restart-recovery/requeue endpoints; remaining transport features remain.
- [x] Typed validation, optional bearer authentication, request rate limits, loopback-only host policy, and canonical audit records.
- [~] Controlled loopback HTTP startup/shutdown transport and bounded background task management with explicit lifecycle/audit; restart recovery remains.

## Phase 11 — Local UI — IN PROGRESS

- [~] Framework-independent chat/dashboard view models, durable local session events, typed UI transport/session routes, and dependency-free browser shell/static assets with bilingual Persian/English labels, RTL metadata, actual-state-only projections, task association, archive, privacy filtering, and bounded stream-event projection; richer framework integration remains.
- [x] Task, memory, and research dashboard projections reflect canonical state only; tool/permission/system views remain.

## Phase 12 — Advanced autonomy — IN PROGRESS

- [~] Durable bounded autonomy queue with explicit terminal states, API-visible restart reconciliation/requeue, deterministic due scheduling, timezone-aware deadlines, and expiry; partial-result intervention remains.
- [~] Bounded adaptive replanning proposals with evidence, attempt budget, persistence, and explicit approval/rejection; durable multi-task coordination/isolation policy is implemented, while automatic execution remains.
- [x] Explicit autonomy levels, approvals, prohibited actions, escalation, and global pause with fail-closed decisions.

## Phase 13 — Performance, reliability, security, and release hardening — IN PROGRESS

- [~] Dependency-free bounded benchmark/resource-budget suite covers persistence append/replay, memory query, isolated process execution, and an injected async provider boundary with elapsed-time and peak-allocation reports. `benchmarks/inference_profile.py` now reports sync/async inference latency/throughput, Python allocation, CPU time, best-effort Windows RSS, and explicit unavailable GPU metrics; live model-server and hardware-specific profiling remain.
- [~] JSONL crash-tail, corruption, restart, backup/restore, health-statistics, and multiprocess append stress coverage is implemented; persistence access diagnostics and `app/tools/permissions.py` now provide report-only canonical/backup, root-containment, OS access, and best-effort read-only ACL checks, while privileged ACL fixtures and multi-host execution remain.
- [~] Repository-grounded threat model and regression reviews cover filesystem, process, network, prompt injection, serialization, dependencies, API, and privilege boundaries; explicit exposure validation now covers reverse-proxy bearer requirements and fail-closed multi-user/public-network rejection, while external proxy deployment review remains.
- [~] Deterministic report-only release preflight validates required artifacts, pyproject/uv.lock consistency, offline dependency coverage, tracked secret-like assignments, clean-tree state, and optional local/remote HEAD equality. `app/release/matrix.py` validates local install metadata, version-directed upgrade/rollback candidates, and non-writing JSONL migration checks; `app/release/install.py` now performs a real isolated offline wheel/install/import smoke on the current host and explicitly reports unavailable peer platforms.

## Phase 14 — Extensibility and ecosystem — IN PROGRESS

- [~] Declarative plugin contracts/manifests with capability and permission declarations, explicit test/review/approval/activation lifecycle, process/container isolation requirement, immutable JSONL revisions, rollback, non-executing bundle template/validation, and deterministic archive publishing/verification; optional integrations through canonical tools remain.
- [~] Developer SDK template, host capability/permission compatibility reports, isolation checks, non-executing extension test harness, deterministic batch compatibility matrix, non-executing bundle template/validator, and safe reproducible ZIP publishing are implemented; external registry/publishing automation remains.
- [x] Optional plugin integrations receive only typed application-owned grants for compatible active manifests through canonical tool contracts and declared permissions; no plugin entrypoint is executed or treated as authorization.

## Cross-phase requirements

- [x] Unit tests and static quality gates are established.
- [~] Windows disk-backed failure/recovery/security testing is established and expanding, including crash-tail repair, validated restore, health statistics, multiprocess append stress coverage, current-host offline installation smoke validation, and report-only ACL/root permission checks.
- [~] Deterministic loopback/browser and cross-subsystem disk-backed e2e coverage now exercises HTTP authorization, typed task creation/history, durable restart reconstruction, UI session/message persistence, sensitive filtering, research objective/source/evidence/citation/run persistence, canonical-event consistency, real-browser locale/session/detail navigation, static shell safety, favicon handling, and malformed-request failure; broader subsystem matrix remains.
- [~] Performance benchmark reports and explicit elapsed/allocation resource-budget checks are established for core local paths, with sync/async provider-boundary and host profiling plus explicit unavailable metrics; live model-server and hardware budgets remain.
- [~] Repository-grounded Windows threat model (`amir-ai-threat-model.md`) and security regression suite covering loopback/auth, filesystem containment, report-only root/ACL permission checks, credential redaction, process crash boundaries, typed permission errors, provider disconnect/timeout behavior, and explicit reverse-proxy/multi-user/public exposure profiles; external proxy controls remain.
- [x] Documentation synchronization process.
- [~] Reports are maintained for completed slices and current project status; `reports/CONTINUATION_AUDIT.md` records repository-grounded subsystem status and gaps. Historical report drift and formal reports for every historical phase remain.

## Phase completion record

### Phase 1

- Status: COMPLETE
- Baseline commit: `1e63287`
- Verified baseline: 12 tests passed before Phase 2.
- Main limitation: no autonomous orchestration, tools, memory, verification, or recovery controller.

### Phase 2

- Status: COMPLETE
- Implementation commit: `885882f`
- Final release commit: `a17ab188dc3384600baaa809f721ba4fd7ce9a50`
- Verified suite: 29 passed.
- Quality: Ruff, format, dependency, lock, diff, secret, and large-file checks passed.
- Main limitations: checkpoint/event writes are independently durable; no executor or recovery controller.

### Phase 3

- Status: CORE + EXECUTION HARDENING VERIFIED — multi-process stress and bounded replay benchmark acceptance verified; crash injection at every write boundary remains.
- Start state: clean remote `main` at `11697d3c`.
- Core deliverables: verification engine, recovery controller, canonical read-only tool registry, operation identity/idempotency, and bounded executor integration.
- Verified suite after integration: **85 passed**.
- Core quality gates: Ruff, format, dependency, lock, and diff checks passed.
- Remaining acceptance: systematic crash injection at every checkpoint/event write boundary (process-level stress and replay/performance benchmarks are verified).
- Next concrete action (Phase 4 lease work): extend lease-fencing tests to stale workers during live tool calls and process-crash/recovery boundaries; then strengthen pause/resume and process-isolated timeout behavior.
