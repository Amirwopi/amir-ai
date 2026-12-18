# Development Status

## Current phase

**Phase 3 core and bounded Phase 4 provider-driven execution are verified; Phases 5–14 have substantial tested foundations but remain in progress. Cross-process checkpoint lease fencing is implemented in the current working tree and verified by focused tests.**

## Released baseline

- Phase 1 release baseline: `1e63287`; local llama-server foundation verified with **12 passed** before Phase 2.
- Phase 2 implementation: `885882f`; final release state: `a17ab188dc3384600baaa809f721ba4fd7ce9a50`.
- Phase 2 suite: **29 passed**.
- Repository uses Python 3.11 through uv, Pydantic v2, httpx, pytest, and Ruff.
- Existing local runtime remains external at `D:\local-model\llama.cpp`; no model files were changed.
- No SQLite, cloud LLM, 9router, or external inference fallback was introduced.

## Implemented in Phase 2 — COMPLETE

- Structured JSON operational logging with context IDs, recursive secret redaction, exception preservation, console output, and rotating files.
- Read-only local inference diagnostics and Windows diagnostics script.
- Schema-validated append-only JSONL event records with IDs, timestamps, schema versions, correlation/causation, task/session IDs, provenance, fsync, locking, bounded iteration, tail recovery, corruption detection, backup, and restore.
- Typed task lifecycle states, explicit transitions, event-sourced replay, optimistic concurrency, and persisted-history validation.
- Atomic per-task checkpoints preserving active/completed/pending state and conservative interrupted-operation decisions.

## Implemented in Phase 3 — TESTED, core and hardening scope

- `app/verification/`: provider-independent typed verification contracts and deterministic rules for file existence, content, hashes, directory structure, injected process exit codes, JSON/TOML structure, and expected outputs.
- Verification statuses are `PASS`, `FAIL`, `INCONCLUSIVE`, and `ERROR`; results carry evidence, provenance, timing, and bounded timeout/read budgets.
- Verification never spawns a process unless an explicit runner is injected; subprocess execution is opt-in and allowlisted with `shell=False`.
- Verification results can be recorded as `task.verification_recorded` canonical events with task/correlation/session context.
- `app/recovery/`: dry-run recovery reconciliation between task event history and checkpoint documents; detects missing/orphaned/corrupt checkpoints, boundary mismatches, invalid history, and interrupted tasks.
- Recovery distinguishes repeatable restart/resume from uncertain non-repeatable work requiring human reconciliation and records non-dry-run recovery attempts as canonical events.
- `app/tools/`: model-independent versioned tool contracts, typed arguments/results/errors, permissions/risk metadata, registry discovery/validation, timeout/output bounds, and canonical invocation audit events.
- Safe read-only filesystem tools for bounded directory listing, metadata, and UTF-8 file reading with explicit allowed roots, traversal checks, and symlink containment checks.
- Phase 3 focused and integration tests use temporary disk storage and preserve the local-first architecture.
- `app/agent/`: bounded explicit-plan Agent Core, plan/DAG/policy validation, fail-closed provider preparation, approval gating, cooperative controls, checkpointed execution, step/final verification, persisted budgets, checkpoint-backed ownership leases, clarification continuation, validated provider-driven execution, verification/tool integration, operation identity, and restart replay prevention.
- `app/execution_identity.py`: deterministic operation IDs, idempotency keys, and conservative boundary classification.
- Tool and checkpoint contracts carry operation/idempotency metadata without coupling to model output format.

## Verification

- Current integrated suite: **239 passed** (`uv run pytest -q`, 2026-12-18; includes the checkpoint lease claim/fencing changes and the strategy-proposal and procedure promotion/rollback tests).
- `uv run ruff check app tests`: passed.
- `uv run ruff format --check app tests`: passed (165 files).
- `uv run uv pip check --python .venv\Scripts\python.exe`: passed for all 21 installed packages.
- `uv lock --check`: passed.
- `git diff --check`: passed.
- Disk-backed restart/idempotency, invalid-plan, budget, cancellation, recovery, multi-process writer stress, and bounded replay benchmark tests all pass.

## Architectural decisions

- Canonical events remain separate from operational logs and are stored in JSONL, not SQLite.
- Verification is provider-independent and does not trust model-generated success claims.
- Recovery inspects both canonical task history and checkpoint documents and does not mutate task status automatically.
- Read-only tools require canonical contracts and explicit filesystem roots; model tool-call syntax is not authorization.
- Tool audit events retain metadata and redacted arguments but do not store raw tool result payloads.
- The inference adapter remains isolated under `app/inference`; Phase 3 does not depend on a particular model, and empty optional reasoning settings are omitted from provider requests.

## Known limitations and risks

- Checkpoint and checkpoint-event writes remain independently durable rather than one cross-file transaction; recovery detects boundary mismatches and escalates them.
- Operation identity/idempotency is integrated for the bounded explicit-plan executor; broader future action types still need extension.
- Recovery decisions are applied only for safe repeatable/pending paths; uncertain work remains explicitly held for reconciliation.
- Event replay is linear; indexing/compaction and performance benchmarks are future work.
- No full process-level multi-writer stress suite, disk-full simulation, or performance benchmark exists yet.
- Filesystem tools have an unavoidable local TOCTOU window between safe resolution and open on Windows; this is documented in the Phase 3 report.
- Timed-out third-party tool handlers run in daemon threads if they ignore the cooperative deadline; future execution isolation may require process boundaries.
- Checkpoint owner/lease identity is fenced on executor-owned writes in the current working tree; task event transitions and checkpoint writes remain separate durable operations, and cross-process executor crash/race coverage is still incomplete beyond atomic checkpoint-claim competition.
- Memory foundation now includes canonical JSONL records, provenance/confidence/privacy/retention metadata, deterministic exact/metadata retrieval, bounded working memory, export redaction, auditable deletion, inspection/correction history, idempotent episodic projection from verified task histories, a replaceable local embedding boundary with rebuildable semantic indexing, versioned procedural memory with guarded activation, and explicit conflict review without automatic resolution.
- `app/learning/` provides append-only outcome evidence, explicit feedback, deterministic metrics, and regression reports; `strategy.py` derives advisory, idempotent strategy proposals that need one explicit named-reviewer decision, and `promotion.py` gates procedure activation on evidence and guarded rollback. It does not modify model weights or execution policy automatically.
- `app/skills/` provides typed capability/permission contracts, immutable revisions, explicit lifecycle gates, restart-safe history, guarded rollback, conservative idempotent DRAFT candidate generation from repeated verified learning patterns, and restart-safe usage analytics.
- `app/research/` provides provider-neutral objectives, source/evidence/citation/run contracts, trust labels, freshness metadata, append-only JSONL storage, bounded untrusted-content controls, an explicit-root local/project search adapter, and citation-backed summaries with contradiction review.
- `app/memory/` provides deterministic working-memory ordering under rapid same-timestamp writes through append-order tie-breaking.
- `app/persistence/` provides canonical append-only JSONL stores with schema validation, duplicate-ID rejection, cross-thread/process locking, fsync, incomplete-tail recovery, bounded iteration, read-only health statistics, validated atomic backup/restore, report-only canonical/backup access diagnostics, and a separate canonical event store. Crash-tail, corruption, restore-preservation, and multiprocess append stress tests cover the principal local failure boundaries.
- `app/tools/permissions.py` provides report-only root containment, OS readability/writability, and best-effort read-only `icacls`/`getfacl` inspection with explicit unavailable status; `tests/unit/test_filesystem_permissions.py` covers disk-backed containment, missing targets, and non-mutating ACL command usage.
- `benchmarks/resource_budgets.py` provides dependency-free bounded measurements for persistence append/replay, memory query, and isolated process execution, with explicit elapsed-time and peak-allocation budgets and machine-local reports.
- `benchmarks/inference_profile.py` profiles injected synchronous and asynchronous provider-boundary callables for latency, throughput, Python peak allocation, CPU process time, best-effort Windows RSS, and optional injected GPU memory; unavailable telemetry is explicit, and the async test exercises `LlamaCppProvider.chat` through an injected transport without starting a model server.
- `app/api/` provides a dependency-free typed local service boundary for health, tasks/history, memory, research objectives, diagnostics, model discovery, safe configuration, bounded streaming, read-only tools discovery/validation, and explicit autonomy restart reconciliation/requeue routes with loopback policy, bearer auth, rate limits, validation, audit events, a standard-library loopback HTTP transport with explicit start/stop lifecycle, and a bounded background task manager with cooperative cancellation/shutdown. `tests/e2e/test_loopback_lifecycle.py` verifies HTTP authorization, durable task creation/history, restart reconstruction, and malformed-request failure.
- `app/ui/` provides framework-independent chat/dashboard view models and pure projections with actual-state-only semantics, Persian/English labels, RTL metadata, a durable append-only session store with task association/archive protection/deterministic ordering/sensitive-message filtering, typed UI transport routes with bounded stream-event projection, and a dependency-free browser shell/static assets served by the loopback transport. `tests/e2e/test_browser_lifecycle.py` plus real-browser validation cover locale/RTL switching, session creation, detail/back navigation, persistence, task association, sensitive filtering, restart reload, favicon handling, static shell safety, and malformed UI requests. Richer browser framework integration remains.
- `app/autonomy/` provides explicit observe/suggest/approval-required/bounded-execute levels, prohibited-action checks, escalation, approvals, global pause, a durable bounded queue that marks interrupted queued/running jobs `REQUIRES_RECONCILIATION` after restart, deterministic due scheduling with timezone-aware deadlines/expiry, durable coordination groups with pause/concurrency/isolation policy, and proposal-only bounded adaptive replanning with evidence/attempt budgets. It evaluates policy, queue, scheduling, coordination, and replan state only; it does not infer interrupted success or execute proposals.
- `app/hardening/` provides a Windows-compatible `spawn` process boundary for picklable callables, classifying explicit success, child failure, crash, timeout, cancellation, and launch failure without inferring success from abnormal termination.
- `tests/unit/test_permission_disconnect.py` pins typed filesystem `permission_denied` mapping and provider disconnect/timeout failures as explicit non-success outcomes after retry handling.
- `tests/unit/test_persistence_diagnostics.py` verifies report-only canonical/backup access checks, missing-parent detection without creation, and disk-backed backup/restore history preservation.
- `tests/e2e/test_subsystem_lifecycle.py` exercises one linked disk-backed task, memory, research, UI session, canonical-event, restart reconstruction, sensitive-filtering, and API authorization lifecycle.
- `app/api/exposure.py` provides report-only deployment exposure validation: local single-user is supported, reverse-proxy mode requires bearer auth and warns that TLS/origin/CSRF belong to the proxy, and multi-user/public-network profiles fail closed.
- `amir-ai-threat-model.md` documents repository-grounded assets, trust boundaries, abuse paths, risks, mitigations, residual gaps, and manual-review focus paths; `tests/unit/test_security_regressions.py` pins loopback/auth, filesystem containment, credential redaction, process-crash, and transport defaults.
- `app/release/` provides report-only release preflight checks for required artifacts, pyproject/uv.lock consistency, offline dependency coverage, tracked secret-like assignments, clean Git state, and optional remote-main synchronization. `validate_jsonl_migration` validates typed source records, duplicate IDs, source/destination aliasing, and destination overwrite safety without writing migration output. `validate_release_matrix` adds local install metadata, version-directed upgrade/rollback candidate checks, and non-writing migration scenarios without package/network commands. `validate_offline_install` builds a wheel, creates an isolated environment, installs with offline/no-index/no-deps flags, runs an import smoke, and explicitly marks unavailable peer interpreters.
- `app/plugins/` provides declarative plugin manifests with typed capabilities/permissions, logical entrypoint references, explicit process/container isolation, immutable JSONL revisions, test/review/approval/activation gates, and append-only rollback; registration and lifecycle transitions do not execute plugin code. `app/plugins/sdk.py` adds draft templates, host compatibility reports, and a non-executing extension test harness; `app/plugins/matrix.py` adds stable batch compatibility reporting and duplicate revision detection; `app/plugins/bundle.py` adds a non-executing bundle template/validator for manifest/docs/tests, draft-only status, and symlink containment, plus deterministic ZIP publishing and archive verification with digest metadata. `app/plugins/integration.py` issues typed grants only for compatible active manifests through canonical tool contracts and declared permissions.

## Next concrete actions

1. Extend lease ownership validation to process-crash/recovery boundaries and test stale-worker races during a live tool invocation.
2. Strengthen pause/resume boundaries, cancellation semantics, and process-isolated timeout handling.
3. Add checkpoint/event crash-boundary and disk-failure tests, then reconcile older project/phase reports against current implementation.
4. Continue deterministic memory retrieval evaluation and wire approved strategy proposals into the planner/tool/recovery/retrieval runtime behind explicit approval.
