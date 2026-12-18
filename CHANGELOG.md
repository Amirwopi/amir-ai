# Changelog

## Unreleased

### Phase 11 — Local UI completion (2026-12-18)

- Completed the local UI as a fully integrated, dependency-free browser dashboard (`docs/UI.md`): seven views — chat, tasks, memory, research, tools/permissions, system, autonomy/interventions — served as static assets by the existing loopback transport with no new runtime dependencies and no framework/build step.
- Rewrote the browser shell (`app/ui/browser_html.py`, `browser_css.py`, `browser_js.py`, composed by `app/ui/browser.py`): centralized English/Persian dictionaries with persisted language preference, full RTL/LTR switching, responsive layouts with verified no-overflow at narrow widths, visible focus states, loading/empty/error states, and a typed API client layer with timeouts, bearer handling, and reconnection-aware status.
- Chat workspace: durable session create/rename/archive/reopen (new `renamed`/`reopened` append-only events), message timestamps, task association, incremental NDJSON streaming with bounded buffering and sequence deduplication, stream cancellation, and honest interrupted/failed states that never append fabricated assistant turns.
- Added dashboard read contracts without touching canonical writers: `tasks.list` (bounded newest-first, session-aware via the new `Task.session_id`), `research.objectives.list`, `research.objective.detail`, and `system.status` (composed store health, enforced permission posture, per-subsystem availability flags, optional real global-pause state via `pause_provider`, model info, queue/intervention summaries).
- Security: `/v1/ui` now enforces the optional bearer token like `/v1/dispatch` and `/v1/stream` (regression-tested); tokens live only in browser memory; all rendering is `textContent`-based with regression tests proving no `innerHTML`/`eval`/unsafe injection; sensitive messages and records remain backend-filtered.
- Tests: 29 new unit/HTTP-e2e tests plus 12 real-browser Playwright E2E tests (Chromium) covering language/RTL persistence, streaming and cancellation, unavailable-stream honesty, sensitive filtering, session lifecycle, all dashboard views, intervention acknowledge flow, server-restart durability, narrow-viewport overflow, keyboard send, and visible focus; the Playwright suite skips honestly when Playwright is absent, keeping the core dependency-free suite intact.
- Synchronized `README.md`, `docs/API.md`, `docs/UI.md`, `TESTING.md`, `TODO.md`, `DEVELOPMENT_STATUS.md`, `reports/PROJECT_STATUS.md`, and `reports/CONTINUATION_AUDIT.md` with the verified 352-test state.

### Reliability hardening continuation (2026-12-18)

- Added systematic crash-injection acceptance (`tests/stress/test_crash_injection.py`): real `os._exit` crashes at every durable write boundary — claim/active/completion checkpoint events and files, step-started/step-completed events, live tool calls, torn JSONL tails, and simulated disk-full — each verifying store integrity, conservative recovery decisions, and exact-once execution semantics for repeatable versus non-repeatable work.
- Made checkpoint persistence canonical-first: the checkpoint event now leads the derived document under the store lock, so a crash between the two writes is always a detectable, reportable mismatch and the event history is never behind the index.
- Added stale-lease reclaim (`lease_holder_is_stale`, `process_is_alive`): leases of provably dead owner processes are reclaimable on the same host, unexpired live owners stay fenced, foreign owner IDs keep prior semantics, and recovery reports stale/live leases as warning/info issues; Windows uses the Win32 query API because `os.kill(pid, 0)` terminates processes there.
- Added cross-process lease-fencing acceptance (`tests/stress/test_lease_fencing.py`): a live worker losing its lease during a real blocking tool call returns a typed ownership error without recording completion; concurrent claimers elect exactly one owner; fenced writes reject the losing process.
- Honored cancel/pause at the earliest safe boundary after blocking tool calls: the step outcome is durably recorded first, cancellation wins over failure, and paused usage persists for exact resume (`tests/unit/test_agent_interruption.py`).
- Added deterministic semantic retrieval evaluation (`app/memory/evaluation.py`) with a fixed corpus and MRR/recall@k/precision@k/NDCG metrics that never mutate stores.
- Added approved strategy application to the live runtime (`app/learning/application.py`): named-reviewer approval activates one registered strategy per area through fail-closed, durable, idempotent, audited callbacks with restart restore and audited rollback.
- Added a bounded opt-in web research adapter (`app/research/web.py`): injected transport, explicit host allowlist (including redirect containment), page/total byte budgets, text-only content policy, binary refusal, hashing, untrusted labeling, and injection-safe text extraction.
- Added `system.restart_recovery` API route running audited reconciliation, plus bounded concurrent-connection admission (`ConnectionGuard`, `max_concurrent_connections`) for the loopback transport.
- Added partial-result intervention tracking (`app/autonomy/intervention.py`) with API-visible dashboard views and bounded, audited, approved-replan execution (`app/autonomy/replanning.py`, `app/autonomy/replan_execution.py`).
- Added release tooling: multi-host validation matrix runner (`app/release/host_matrix.py`), live inference profiling harness (`benchmarks/live_inference_profile.py`) that degrades honestly without a running server, proxy deployment review (`app/release/proxy_review.py`, `docs/REVERSE_PROXY_DEPLOYMENT.md`), and filesystem plugin registry publishing automation (`app/plugins/registry.py`).
- Added a cross-subsystem e2e lifecycle (`tests/e2e/test_recovery_intervention_lifecycle.py`) covering crash → recovery → intervention → dashboard → approved replan over shared canonical state.
- Reconciled `TODO.md`, `DEVELOPMENT_STATUS.md`, `reports/PROJECT_STATUS.md`, `reports/CONTINUATION_AUDIT.md`, `README.md`, and `TESTING.md` with the verified 323-test state.

### Phase 3 — reliable execution foundation

- Added deterministic provider-independent verification contracts and rules with evidence, provenance, explicit statuses, and budgets.
- Added canonical verification history events through the JSONL event store.
- Added restart recovery reconciliation for task histories and checkpoints, including dry-run, boundary detection, and conservative human-review decisions.
- Added model-independent versioned tool contracts and an audited read-only registry with typed validation, limits, and error categories.
- Added bounded read-only filesystem tools for directory listing, metadata, and UTF-8 file reads with explicit roots and traversal/symlink containment.
- Added deterministic operation IDs, idempotency keys, checkpoint boundary metadata, and successful logical-call replay protection.
- Added bounded explicit-plan Agent Core, planner/policy validation, checkpointed executor, verification integration, cancellation, and disk-backed restart resume.
- Added capability-gated intent analysis and structured JSON provider-plan validation that fails closed before tool execution.
- Added approval gating, final verification, persisted checkpoint budget usage, and checkpoint-backed ownership lease enforcement.
- Added clarification continuation state/events and validated provider-driven end-to-end execution.
- Added Windows multi-process JSONL writer stress coverage and a bounded replay benchmark.
- Added canonical persistent memory contracts and JSONL-backed memory/working-memory projections with retrieval attribution, expiry, export redaction, and auditable deletion.
- Added idempotent episodic-memory projection from completed PASS-verified task histories with source-event attribution.
- Added inspection and auditable correction workflows that preserve immutable memory history.
- Added a replaceable local embedding provider boundary and atomic rebuildable semantic index with metadata filtering.
- Added versioned procedural memory with explicit preconditions, outcomes, known failures, verification references, and guarded activation.
- Added deterministic procedural conflict detection and explicit human-review state without automatic resolution.
- Added append-only learning evidence, explicit feedback, deterministic outcome metrics, and regression reports without automatic strategy changes.
- Added advisory, idempotent strategy proposals derived from recorded evidence per planning/tool/recovery/retrieval area; a proposal needs one explicit named-reviewer decision and never changes runtime behavior.
- Added evidence-gated procedure promotion (preconditions, expected outcomes, verification references, source-attributed evidence, sample size, no regression, named reviewer for detected conflicts) and append-only guarded rollback to a previously verified ACTIVE revision.
- Fixed a clock-resolution-dependent autonomy scheduler test that compared two separate `datetime.now(UTC)` calls and failed on platforms with microsecond clocks.
- Added typed versioned skill contracts, guarded lifecycle promotion, restart-safe history, and rollback.
- Added conservative idempotent DRAFT candidate generation from repeated source-verified successful patterns.
- Added restart-safe skill usage and lifecycle analytics with deterministic summaries.
- Added provider-neutral research objective/source/evidence/citation contracts with trust labels and bounded append-only storage.
- Added an explicit-root bounded local/project research search adapter that stores matches as untrusted evidence.
- Added citation-backed research claims, deterministic contradiction detection, and explicit review status.
- Added a dependency-free local API service boundary with typed routes, loopback policy, bearer authorization, rate limiting, validation, and audit events.
- Added a standard-library loopback HTTP transport with explicit startup/shutdown lifecycle.
- Added a bounded background task manager with cooperative cancellation, shutdown, queue limits, and canonical lifecycle audit events.
- Added read-only diagnostics, model discovery, and redacted configuration API routes with injected provider boundaries.
- Added framework-independent bilingual/RTL UI chat/dashboard view models with actual-state-only projections.
- Added fail-closed autonomy levels, approval/prohibited-action/escalation policy evaluation, and global pause controls.
- Added a durable bounded autonomy queue with explicit terminal states, conservative restart reconciliation, and explicit requeue.
- Added proposal-only bounded adaptive replanning with evidence links, attempt budgets, and explicit approval/rejection.
- Added bounded auditable API streaming with UTF-8 byte/chunk limits, cooperative cancellation, terminal markers, and NDJSON transport.
- Added read-only API tools discovery, description, and argument-validation routes backed by the explicit tool registry; API routes never invoke tools.
- Added API autonomy reconciliation and explicit requeue routes; interrupted work remains non-success until explicitly reconciled.
- Fixed working-memory compaction/snapshot ordering when rapid writes share a timestamp by using deterministic append-order tie-breaking.
- Added durable local UI session events/projections with task association, archive protection, deterministic ordering, and sensitive-message filtering.
- Added typed UI transport/session routes and bounded stream-event projection without fabricated state.
- Added deterministic bounded autonomy scheduling with timezone-aware `not_before`/deadline metadata and persisted expiry transitions.
- Added durable multi-task coordination groups with pause state, concurrency budgets, and group-isolated due-job filtering without automatic execution.
- Added a dependency-free browser UI shell with loopback-served HTML/CSS/JavaScript, RTL locale switching, typed session operations, and actual-state-only rendering.
- Added a Windows-compatible process-isolated execution boundary with explicit success/failure/crash/timeout/cancellation outcomes and no success inference after abnormal termination.
- Added the repository-grounded `amir-ai-threat-model.md` and security regressions for loopback/auth, filesystem containment, credential redaction, process crash boundaries, and transport defaults.
- Added deterministic report-only release preflight validation for required artifacts, lock consistency, tracked secret-like assignments, clean-tree state, and optional remote synchronization.
- Added declarative plugin manifests and an append-only lifecycle store with capability/permission declarations, explicit isolation, approval gates, and rollback without executing plugin code.
- Added a developer-facing plugin SDK template, host compatibility reports, and a non-executing extension test harness.
- Added canonical plugin integration authorization that grants only compatible active manifests access to declared canonical tool permissions and preserves explicit approval gates.
- Added deterministic plugin batch compatibility reporting with stable ordering and duplicate revision detection, without loading plugin entrypoints.
- Added report-only canonical/backup persistence access diagnostics and disk-backed backup/restore round-trip coverage without creating or mutating paths during inspection.
- Added a cross-subsystem disk-backed e2e lifecycle covering linked task, memory, research, UI session, canonical events, restart reconstruction, sensitive filtering, and API authorization.
- Added richer real-browser UI validation for locale/RTL switching, session creation, detail/back navigation, live status clearing, and favicon handling without adding a mandatory browser dependency.
- Added report-only Windows filesystem permission validation for root containment, readability/writability, and best-effort read-only `icacls` inspection with explicit unavailable status.
- Added non-executing plugin bundle templates and validators for manifest/docs/tests requirements, draft-only packaging, and symlink containment.
- Added deterministic plugin ZIP publishing and manifest-only archive verification with safe-path checks, overwrite protection, and SHA-256 metadata; no plugin entrypoint is imported or executed.
- Added JSONL persistence health statistics plus crash-tail, corruption, backup/restore, restore-preservation, and expanded multiprocess append stress coverage.
- Added dependency-free bounded performance/resource-budget measurements for persistence, replay, memory query, and isolated process execution.
- Added the first deterministic loopback end-to-end scenario covering HTTP authorization, durable task state, restart reconstruction, and malformed-request failure.
- Extended report-only release validation with offline dependency coverage and safe JSONL migration validation for corrupt/duplicate records, source aliasing, and destination overwrite protection.
- Added dependency-free injected inference/host-resource profiling for latency, throughput, Python allocation, CPU time, best-effort RSS, and explicit unavailable GPU telemetry.
- Added async provider-boundary profiling and deterministic `LlamaCppProvider.chat` transport coverage without starting a model server or requiring credentials.
- Added permission and disconnect regressions proving filesystem permission errors and inference provider timeouts/disconnects remain typed, explicit, and fail-closed.
- Added explicit API deployment exposure validation for local single-user, authenticated reverse-proxy, unsupported multi-user, and unsupported public-network profiles.
- Added browser session lifecycle end-to-end coverage for durable UI state, task association, sensitive filtering, static shell safety, restart reload, and malformed requests.
- Added report-only installation/upgrade/rollback matrix validation for local metadata, version direction, offline dependency gaps, and non-writing JSONL migrations.
- Added an isolated offline installation smoke matrix that builds a wheel, installs it with no network/index/dependencies, runs an import smoke, and explicitly reports unavailable peer platforms.
- Fixed provider request construction so empty optional reasoning settings are omitted rather than sent as invalid empty values.
- Added 193 focused/integration/stress/e2e tests; the integrated suite now contains 222 tests.

Phase 3 core and execution hardening are verified for the implemented explicit-plan scope. Process-isolated timeout, cross-process lease coordination, crash-boundary, and large-history performance hardening remain future work.

### Phase 2 — durable task foundation

- Added structured operational JSON logging with context IDs, redaction, exception preservation, and rotating files.
- Added read-only local inference diagnostics.
- Added append-only schema-versioned JSONL event storage with fsync, locking, tail recovery, backup, and restore.
- Added typed task lifecycle states, explicit transition validation, event replay, and optimistic concurrency checks.
- Added atomic resumable task checkpoints with conservative interrupted-operation decisions.
- Added disk-backed reliability tests for persistence, corruption, restart reconstruction, concurrency, duplicate IDs, redaction, rotation, and inconsistent history rejection.

### Added

- Provider-independent inference contracts and local llama-server adapter.
- Health/model discovery, SSE streaming, bounded retries, and explicit error types.
- Application-owned model metadata/capability profile and in-memory model registry.
- Windows setup and health diagnostics.
- Unit tests and architecture/configuration/testing/security documentation.

### Changed

- Model selection is no longer forced to a Qwen or `local-model` default.
- Unconfigured model selection resolves only when llama-server advertises exactly one model.
- Optional reasoning parameters are omitted unless explicitly configured.
- Empty API keys are omitted instead of sending `Bearer None`.

### Not implemented yet

Agent orchestration, memory, executable tools, deterministic verification, recovery controller, learning, skills, research, and UI remain planned phases. Durable task state and checkpoints are implemented in this release.
