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
- Phase 3 — **COMPLETE**: systematic crash injection at every durable write boundary is verified by `tests/stress/test_crash_injection.py`; canonical-first checkpoint/event ordering makes the event history lead the derived document; persistence stress and bounded replay benchmarks verified.
- Phase 4 — **COMPLETE**: cross-process lease fencing now covers stale workers during live tool calls and process-crash/recovery boundaries (`tests/stress/test_lease_fencing.py`, crash-injection suite), stale leases of provably dead owner processes are reclaimable (`lease_holder_is_stale`), checkpoint/event persistence is canonical-first, and cancel/pause are honored at the earliest safe boundary after a blocking tool call (commits `4b17077`, `79c01ac`).
- Phases 5–10 and 12 — **COMPLETE**: deterministic semantic retrieval evaluation (`app/memory/evaluation.py`), approved strategy application to the live runtime (`app/learning/application.py`), bounded isolated web research adapter (`app/research/web.py`), API restart recovery with bounded transport admission (`system.restart_recovery`, `ConnectionGuard`), tool/permission/system dashboard views, partial-result interventions (`app/autonomy/intervention.py`), and bounded audited approved-replan execution (`app/autonomy/replan_execution.py`).
- Phases 11, 13, 14 — **IN PROGRESS** with precise remainders: richer browser framework integration (11); live hardware/model-server measurements and privileged ACL fixtures (13, harness and multi-host runner implemented; measurements require real hardware); external network registry protocols (14, filesystem registry implemented).
- Latest verification on 2026-12-18: `uv run pytest -q` — **323 passed**; Ruff, formatting, dependency check, lock check, and diff check passed.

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

## Phase 3 — Reliable execution foundation — COMPLETE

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

## Phase 4 — Agent Core, Planner, and Executor — COMPLETE

- [x] Explicit task submission and bounded Agent Core lifecycle.
- [x] Ownership, cancellation, pause/resume, timeout, and budgets; cooperative controls, approval gating, final verification, persisted budgets, clarification continuation, and a process-isolated timeout/crash boundary are implemented. Cancel/pause are honored at the earliest safe boundary after a blocking tool call, with the completed step durably recorded first (`tests/unit/test_agent_interruption.py`).
- [x] Fail-closed provider capability analysis and structured JSON planning preparation.
- [x] Structured explicit planner validation with versioned plans, permissions, and dependencies.
- [x] Bounded explicit-plan executor with checkpoints, tools, verification, idempotency, cancellation, restart resume, final verification, budget persistence, and ownership checks.
- [x] Cross-process lease fencing: atomic claim and fenced checkpoint persistence; stale workers lose ownership during live tool calls without recording completion (`tests/stress/test_lease_fencing.py`), crashed owners' leases are reclaimable after liveness proof (`lease_holder_is_stale`), and crash boundaries are covered end to end.
- [x] Execution policy for read-only permissions, risk, plan bounds, and approval requirements.
- [x] Clarification continuation and end-to-end provider execution through validated structured plans.

## Phase 5 — Persistent memory foundation — COMPLETE

- [x] Unified canonical memory interface, schemas, provenance, confidence, retention, privacy, and append-only deletion events.
- [x] Restart-safe bounded working memory and deterministic context compaction.
- [x] Structured episodic memory derived idempotently from completed, PASS-verified task histories with source attribution.
- [x] Exact and metadata retrieval with deterministic relevance scoring and attribution.
- [x] User/session memory scoping, expiration, export redaction, deletion, inspection, and auditable correction workflows.

## Phase 6 — Semantic and procedural memory — COMPLETE

- [x] Replaceable local embedding abstraction with dependency-free deterministic baseline.
- [x] Rebuildable/incremental semantic index with metadata/kind filtering and restart persistence; deterministic evaluation corpus with MRR/recall@k/precision@k/NDCG@k metrics and non-mutating reports (`app/memory/evaluation.py`, `tests/unit/test_memory_evaluation.py`).
- [x] Versioned procedures with explicit preconditions, expected outcomes, known failures, verification references, and guarded lifecycle promotion.
- [x] Evidence-linked procedural revisions, deterministic conflict detection, and explicit human-review state without automatic resolution.

## Phase 7 — Experience-based learning — COMPLETE

- [x] Collect typed learning evidence for outcomes, efficiency, failures, recovery, source events, and explicit feedback.
- [x] Define deterministic evaluation metrics and regression detection reports without automatic behavior changes.
- [x] Improve planning/tool/recovery/retrieval strategies from evidence: `app/learning/strategy.py` derives deterministic, idempotent, advisory proposals; `app/learning/application.py` applies approved proposals to the live runtime through application-registered named strategies with fail-closed unknown-strategy handling, durable idempotent activations, canonical audit events, restart restore, and audited rollback (`tests/unit/test_learning_application.py`).
- [x] Version, validate, promote, and roll back learned procedures safely: `app/learning/promotion.py` gates activation on preconditions, expected outcomes, verification references, source-attributed evidence, sample size, no regression, and a named reviewer for detected conflicts; `ProcedureStore.rollback` appends a new revision restoring a previously verified ACTIVE revision without rewriting history.
- [x] Explicitly avoid claims of automatic neural-weight modification; learning is limited to application-owned evidence, metrics, and guarded procedure/skill lifecycle state (no neural-weight training).

## Phase 8 — Skill engine and lifecycle — COMPLETE

- [x] Skill contracts, metadata, capabilities, permissions, dependencies, provenance, and test references.
- [x] Candidate skill creation from repeated successful, source-verified patterns; candidates remain DRAFT and require explicit review.
- [x] Unit/restart/lifecycle/rollback regression tests for the implemented scope.
- [x] DRAFT, TESTING, REVIEW_REQUIRED, APPROVED, ACTIVE, DEPRECATED, REJECTED, ROLLBACK lifecycle.
- [x] Version history, guarded promotion policy, rollback, and restart-safe usage analytics.

## Phase 9 — Research engine — COMPLETE

- [x] Research objectives, source/evidence/citation contracts, freshness, trust, and provenance-preserving JSONL storage.
- [x] Bounded local/project search adapter with explicit roots; bounded opt-in web adapter (`app/research/web.py`) with explicit host allowlist, injected transport (no network capability without one), per-page/total byte budgets, text-only content types, script/style-stripped injection-safe extraction, content hashing, and untrusted-content labeling (`tests/unit/test_research_web.py`).
- [x] Evidence-backed citation summaries with deterministic contradiction detection and explicit review state.
- [x] Untrusted-content labeling and source-count/content-size/orphan-link controls; prompt-injection isolation is enforced by treating fetched content strictly as data.

## Phase 10 — Local API/service layer — COMPLETE

- [x] Dependency-free local API service boundary with health, tasks/history, memory, research objective, diagnostics, models, safe configuration, bounded streaming, read-only tools discovery/validation, explicit autonomy restart-recovery/requeue routes, and `system.restart_recovery` reconciliation with canonical audit records.
- [x] Typed validation, optional bearer authentication, request rate limits, loopback-only host policy, and canonical audit records.
- [x] Controlled loopback HTTP startup/shutdown transport with bounded concurrent admission (`ConnectionGuard`, 503 `server_busy` with `Retry-After`), bounded background task management with explicit lifecycle/audit, and restart recovery integration (`tests/unit/test_api_restart_recovery.py`).

## Phase 11 — Local UI — COMPLETE

- [x] Framework-independent chat/dashboard view models, durable local session events, typed UI transport/session routes, and dependency-free browser assets with bilingual Persian/English labels, RTL metadata, actual-state-only projections, task association, archive, privacy filtering, and bounded stream-event projection.
- [x] Task, memory, and research dashboard projections reflect canonical state only; tool, permission, and system views are implemented (`ToolView`, `PermissionView`, `SystemView` with `tool_views`/`permission_view`/`system_view` projections, bilingual labels, and honest absent-registry semantics; `tests/unit/test_ui_views.py`).
- [x] Full browser dashboard integration (`docs/UI.md`): seven views — chat, tasks, memory, research, tools/permissions, system, autonomy/interventions — all bound to the real loopback API (`/v1/ui`, `/v1/dispatch`, `/v1/stream`) with typed client layer, timeouts, error/loading/empty states, and reconnection-aware status.
- [x] Chat workspace: create/rename/archive/reopen durable sessions, message timestamps, task association, incremental NDJSON streaming with bounded buffering, stream cancellation, honest interrupted/failed states that never append fabricated assistant turns, Persian/English content, XSS-safe code-block rendering (`tests/browser/test_ui_playwright.py`).
- [x] Dashboard read contracts added to the API without touching canonical writers: `tasks.list` (bounded, session-aware), `research.objectives.list`, `research.objective.detail`, and `system.status` (composed health, permission posture, availability flags, pause state, models, queue/intervention summaries); optional `pause_provider` exposes real global-pause state when wired.
- [x] Security hardening: `/v1/ui` now enforces the optional bearer token like every other API route (`tests/unit/test_api_ui_auth.py`); token entry kept in memory only; no unsafe rendering anywhere (`tests/unit/test_ui_dashboard_assets.py`); sensitive messages/records stay backend-filtered.
- [x] Bilingual RTL/LTR: centralized i18n dictionaries, persisted language preference, `dir`/`lang` switching, verified in Chromium including narrow-viewport overflow in both directions.
- [x] Verification: unit + HTTP e2e (stdlib) and 12 real-browser Playwright E2E tests (Chromium; skipped honestly when Playwright is absent) covering streaming, cancellation, interventions, restart durability, keyboard access, focus visibility, and responsive layouts.

## Phase 12 — Advanced autonomy — COMPLETE

- [x] Durable bounded autonomy queue with explicit terminal states, API-visible restart reconciliation/requeue, deterministic due scheduling, timezone-aware deadlines, expiry, and durable partial-result interventions for failed/expired/reconciliation/partial outcomes with operator acknowledge/resolve and API routes (`app/autonomy/intervention.py`, `tests/unit/test_autonomy_intervention.py`).
- [x] Bounded adaptive replanning proposals with evidence, attempt budget, persistence, and explicit approval/rejection; approved proposals now execute exactly once through the application-owned runner with structural plan validation, per-task execution budget, idempotent replay, and canonical audit events (`app/autonomy/replan_execution.py`); durable multi-task coordination/isolation policy is implemented.
- [x] Explicit autonomy levels, approvals, prohibited actions, escalation, and global pause with fail-closed decisions.

## Phase 13 — Performance, reliability, security, and release hardening — IN PROGRESS

- [~] Dependency-free bounded benchmark/resource-budget suite covers persistence append/replay, memory query, isolated process execution, and an injected async provider boundary with elapsed-time and peak-allocation reports. `benchmarks/inference_profile.py` reports sync/async inference latency/throughput, Python allocation, CPU time, best-effort Windows RSS, and explicit unavailable GPU metrics; `benchmarks/live_inference_profile.py` extends this to a live model server with an honest unavailable report when none is reachable. Live hardware/GPU-specific measurements still require real hardware.
- [~] JSONL crash-tail, corruption, restart, backup/restore, health-statistics, and multiprocess append stress coverage is implemented; systematic crash injection at every durable write boundary is now verified (`tests/stress/test_crash_injection.py`); persistence access diagnostics and `app/tools/permissions.py` provide report-only canonical/backup, root-containment, OS access, and best-effort read-only ACL checks, while privileged ACL fixtures remain.
- [~] Repository-grounded threat model and regression reviews cover filesystem, process, network, prompt injection, serialization, dependencies, API, and privilege boundaries; explicit exposure validation covers reverse-proxy bearer requirements and fail-closed multi-user/public-network rejection, and the deterministic proxy deployment review (`app/release/proxy_review.py` with `docs/REVERSE_PROXY_DEPLOYMENT.md`) automates the external-proxy review; multi-host validation is aggregated by `app/release/host_matrix.py` with typed unavailable reporting.
- [~] Deterministic report-only release preflight validates required artifacts, pyproject/uv.lock consistency, offline dependency coverage, tracked secret-like assignments, clean-tree state, and optional local/remote HEAD equality. `app/release/matrix.py` validates local install metadata, version-directed upgrade/rollback candidates, and non-writing JSONL migration checks; `app/release/install.py` now performs a real isolated offline wheel/install/import smoke on the current host and explicitly reports unavailable peer platforms.

## Phase 14 — Extensibility and ecosystem — IN PROGRESS

- [~] Declarative plugin contracts/manifests with capability and permission declarations, explicit test/review/approval/activation lifecycle, process/container isolation requirement, immutable JSONL revisions, rollback, non-executing bundle template/validation, and deterministic archive publishing/verification; optional integrations through canonical tools remain.
- [~] Developer SDK template, host capability/permission compatibility reports, isolation checks, non-executing extension test harness, deterministic batch compatibility matrix, non-executing bundle template/validator, safe reproducible ZIP publishing, and the content-addressed plugin registry with verify-then-publish automation, idempotent republishing, tamper-detecting install checks, and deterministic listing (`app/plugins/registry.py`, `tests/unit/test_plugin_registry.py`) are implemented; external network registry protocols remain optional.
- [x] Optional plugin integrations receive only typed application-owned grants for compatible active manifests through canonical tool contracts and declared permissions; no plugin entrypoint is executed or treated as authorization.

## Cross-phase requirements

- [x] Unit tests and static quality gates are established.
- [~] Windows disk-backed failure/recovery/security testing is established and expanding, including crash-tail repair, validated restore, health statistics, multiprocess append stress coverage, current-host offline installation smoke validation, report-only ACL/root permission checks, systematic write-boundary crash injection, and cross-process lease/race stress coverage.
- [~] Deterministic loopback/browser and cross-subsystem disk-backed e2e coverage now exercises HTTP authorization, typed task creation/history, durable restart reconstruction, UI session/message persistence, sensitive filtering, research objective/source/evidence/citation/run persistence, canonical-event consistency, real-browser locale/session/detail navigation, static shell safety, favicon handling, malformed-request failure, and the recovery → intervention → operator-decision → dashboard-view lifecycle (`tests/e2e/test_recovery_intervention_lifecycle.py`); broader subsystem matrix remains.
- [~] Performance benchmark reports and explicit elapsed/allocation resource-budget checks are established for core local paths, with sync/async provider-boundary, host profiling, a live-server harness, plus explicit unavailable metrics; live hardware budgets remain.
- [~] Repository-grounded Windows threat model (`amir-ai-threat-model.md`) and security regression suite covering loopback/auth, filesystem containment, report-only root/ACL permission checks, credential redaction, process crash boundaries, typed permission errors, provider disconnect/timeout behavior, explicit reverse-proxy/multi-user/public exposure profiles, and the deterministic proxy deployment review; external proxy operational controls remain documented in `docs/REVERSE_PROXY_DEPLOYMENT.md`.
- [x] Documentation synchronization process.
- [~] Reports are maintained for completed slices and current project status; `reports/CONTINUATION_AUDIT.md` records repository-grounded subsystem status and gaps, now updated with the 2026-12-18 hardening continuation; `reports/PROJECT_STATUS.md` and `DEVELOPMENT_STATUS.md` were reconciled with the implemented state. Formal per-phase historical reports for phases 5–14 remain.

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

- Status: COMPLETE — core, execution hardening, persistence stress, bounded replay benchmark, and systematic crash injection at every durable write boundary are verified.
- Start state: clean remote `main` at `11697d3c`.
- Core deliverables: verification engine, recovery controller, canonical read-only tool registry, operation identity/idempotency, and bounded executor integration.
- Verified suite after the hardening continuation: **323 passed** (`tests/stress/test_crash_injection.py` covers event/checkpoint boundaries, torn tails, disk-full, and restart outcomes).
- Core quality gates: Ruff, format, dependency, lock, and diff checks passed.
- Next concrete action: none — Phase 3 acceptance is satisfied; ongoing coverage continues to expand under cross-phase requirements.
