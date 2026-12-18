# Testing

## Automated checks

Run from the repository root:

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run uv pip check --python .venv\Scripts\python.exe
uv lock --check
git diff --check
```

The suite uses injected HTTP/process transports and real temporary disk files for persistence. It does not need a running server and does not download models. Live checks are separate and must be run only against the user's existing local llama-server.

## Phase 2 coverage — 29 tests

- Structured log fields, context propagation, secret redaction, exception trace redaction, and bounded rotating backups.
- Event IDs, schema validation, append/reopen persistence, concurrent store instances, backup/restore, duplicate IDs, and historical preservation.
- Recovery of incomplete final JSONL tails and rejection of complete corrupt records.
- Valid/invalid task transitions, event generation, event-sourced reconstruction, optimistic stale-version rejection, and inconsistent-history rejection.
- Atomic checkpoint persistence, completed/pending step preservation, active-step recovery decisions, and prevention of assuming interrupted work succeeded.

## Phase 3 and bounded Phase 4 coverage — 56 focused/integration tests

- **Verification engine — 18 tests:** typed rule parsing; PASS/FAIL/INCONCLUSIVE/ERROR outcomes; file existence/content/hash checks; directory structure; injected process exit-code checks; JSON/TOML structured data; expected outputs; evidence/provenance; path boundaries; timeout and byte budgets; opt-in allowlisted subprocess behavior.
- **Recovery controller — 14 tests:** dry-run behavior; repeatable restart; pending resume; non-repeatable human reconciliation; missing/orphaned/corrupt checkpoints; event/checkpoint boundary mismatch; invalid task history; safe checkpoint scanning; canonical recovery attempt events.
- **Read-only tools — 14 tests:** discovery; typed contracts; bounded listing/reading; metadata; traversal/absolute/symlink containment; malformed/unknown/version-invalid calls; permission policy; timeout/output limits; redacted audit events.
- **Cross-subsystem integration — 2 tests:** verification and tool audit events share the canonical JSONL stream with task/correlation context; uncertain non-repeatable recovery remains non-automatic in dry-run mode.
- **Bounded execution and preparation — 17 tests:** explicit plan/DAG validation, read-only execution, budgets, cancellation, approval gating, final verification, persisted budgets, ownership lease enforcement, operation identity, idempotency replay, disk-backed restart resume, capability-gated analysis, clarification continuation, structured provider plan validation, and validated provider-driven execution.

## Current integrated suite — 352 tests (+12 Playwright browser E2E)

The current integrated suite contains **352 tests** (verified 2026-12-18; one skip is expected in a venv without Playwright). All current tests pass. Beyond the Phase 1–3 coverage listed above, the integrated suite includes:

- **Lease fencing and stale workers** (`tests/stress/test_lease_fencing.py`): a live worker losing its lease during a real blocking tool call returns a typed ownership error without recording completion; concurrent claimers elect exactly one owner; fenced writes reject the losing process across process boundaries.
- **Systematic crash injection** (`tests/stress/test_crash_injection.py`): `os._exit`-based crashes at every durable write boundary — pre/post claim event and file, pre/post step-started event, active checkpoint event/file, live tool call, step-completed event, completion checkpoint, torn tails, and simulated disk-full — each verifying store integrity, conservative recovery decisions, and that uncertain non-repeatable work is never re-executed while repeatable work runs exactly once.
- **Lease staleness** (`tests/unit/test_lease_staleness.py`): leases of provably dead owner processes are reclaimable, live owners stay fenced, and recovery reports stale leases without blocking auto-recovery.
- **Interruption boundaries** (`tests/unit/test_agent_interruption.py`): cancel/pause requested from inside a running handler are honored immediately after the blocking call; completed steps are durably recorded first; cancellation wins over failure; paused usage persists for resume.
- **Semantic retrieval evaluation** (`tests/unit/test_memory_evaluation.py`): deterministic corpus, MRR/recall@k/precision@k/NDCG metrics, non-mutating measurement, and fixed-provider determinism.
- **Approved strategy application** (`tests/unit/test_learning_application.py`): approval → activation of a real registered runtime strategy, durable/idempotent/audited activation, restart restore, audited rollback, fail-closed rejection of unknown or unapproved candidates.
- **Bounded web research adapter** (`tests/unit/test_research_web.py`): scripted fake transport (no network); out-of-allowlist hosts and schemes never fetched; binary content refused; page/total byte budgets; hashing and untrusted labeling; script/style stripping before matching.
- **API restart recovery and bounded admission** (`tests/unit/test_api_restart_recovery.py`): `system.restart_recovery` reconciles and audits, fails closed without a checkpoint store, and `ConnectionGuard` bounds concurrent loopback connections with honest 503s.
- **Dashboard views** (`tests/unit/test_ui_views.py`): read-only tool/permission/system projections with actual-state-only content.
- **Interventions and approved replans** (`tests/unit/test_autonomy_intervention.py`, replan-execution coverage in the autonomy suites): partial-result intervention tracking with API visibility, and bounded audited execution of approved replans.
- **Release hardening** (`tests/stress/test_release_matrix_live.py`, `tests/unit/test_plugin_registry.py`): multi-host validation reporting, live inference profiling harness acceptance, proxy deployment review generation, and filesystem registry publishing automation with audit events.
- **Cross-subsystem e2e** (`tests/e2e/test_recovery_intervention_lifecycle.py`): crash → recovery → intervention → dashboard → approved replan lifecycle over shared canonical state.

Real-browser validation additionally exercised locale switching, RTL metadata, session creation, detail/back navigation, and clean console behavior through the loopback transport. The exact test count includes the original Phase 1/2 and Phase 3 suites and all later regressions listed in the repository reports.

These are disk-backed tests using pytest temporary directories, not only in-memory mocks. Filesystem permission coverage uses real Windows temporary roots and verifies outside-root denial without mutating ACLs or file contents. Async inference coverage exercises the real provider request/response boundary through an injected transport, without network access or model-server startup. Plugin bundle coverage verifies deterministic byte-identical ZIP publishing, safe archive paths, overwrite protection, digest metadata, and manifest-only round-trip verification. The release smoke validator performs a real current-host Windows wheel build, isolated offline install, and import check.

## Live runtime checks

```powershell
.\scripts\diagnostics.ps1
.\scripts\health-check.ps1
uv run python -m app "Reply with exactly READY"
```

A newly started llama-server can return HTTP 503 with `Loading model` while loading. This is a not-ready state, not a successful health result. Model selection remains configuration/discovery-driven; tests must not hardcode a model requirement.

## Current scope and gaps

Implemented and tested:

- local provider-neutral inference foundation;
- structured operational observability;
- append-only event store and task lifecycle/replay;
- persistent checkpoints and interruption decisions;
- deterministic verification engine;
- recovery reconciliation controller with stale-lease reclaim;
- canonical audited read-only tools;
- bounded explicit-plan Agent Core with approval gating, clarification, and restart-safe idempotency;
- memory layers (working/episodic/semantic/procedural) with correction workflows and retrieval evaluation;
- learning evidence, strategy proposals, approved strategy application, and procedure promotion;
- versioned skills with lifecycle promotion, rollback, and analytics;
- research storage, local search, bounded web adapter, and citation-backed claim review;
- local API/UI with restart recovery, dashboard views, and bounded background jobs;
- autonomy levels, durable queue, interventions, and approved replan execution;
- release preflight, plugin bundling/registry, host-matrix reporting, profiling harnesses, and proxy review.

- **Phase 11 local UI** (`tests/unit/test_ui_session_rename.py`, `test_ui_transport_routes.py`, `test_api_ui_auth.py`, `test_api_dashboard_routes.py`, `test_ui_dashboard_assets.py`, `tests/e2e/test_browser_lifecycle.py`, `tests/browser/test_ui_playwright.py`): durable session rename/reopen, bearer enforcement on `/v1/ui`, dashboard listing/system-status contracts, XSS-safe asset structure, real loopback rename/reopen/dashboard persistence, and 12 real-browser Chromium E2E flows (language/RTL switching and persistence, chat streaming and cancellation, sensitive filtering, rename/archive/reopen, task/memory/research/tools/system/autonomy rendering, intervention acknowledge, restart durability, narrow-viewport overflow in both directions, keyboard send, visible focus).

Known remainders (report-only or hardware-gated):

- live hardware/model-server measurements require real local infrastructure (the harnesses exist and degrade honestly when the server is unavailable);
- privileged Windows ACL fixtures remain report-only to avoid mutating real ACLs;
- external network registry protocols: publishing automation currently targets the filesystem registry;
- large-history performance tuning beyond the bounded replay benchmark.
