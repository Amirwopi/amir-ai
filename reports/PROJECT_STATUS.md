# Amir AI — Project Status

**Status date:** 2026-12-18 (third continuation — Phase 11 Local UI)
**Repository:** `Amirwopi/amir-ai`
**Branch:** `main`
**Latest full test run:** 352 passed + 1 environment-venv Playwright skip (`uv run pytest -q`; the 12 Chromium browser E2E tests pass in a Playwright-enabled venv), Ruff check/format, dependency, lock, and diff checks passed.

## Overall maturity

Amir AI is a local-first agent foundation with a provider-neutral inference
boundary. The application owns persistence, the task domain, verification,
recovery inspection, and the read-only tool boundary independently of the local
llama.cpp runtime; there is no cloud inference fallback. After the 2026-12-18
hardening continuation, Phases 1–10 and 12 are complete; Phases 11, 13, and 14
remain in progress with precise, environment-dependent remainders recorded in
`TODO.md`.

## Completed phases

- **Phase 1** — provider-neutral local llama-server integration, model
  discovery/registry, configuration validation, health, streaming, bounded
  retries, Windows diagnostics.
- **Phase 2** — structured operational logs with redaction, append-only
  schema-versioned JSONL events with locking/fsync/tail recovery/corruption
  handling, typed task lifecycle with event replay and optimistic concurrency,
  atomic checkpoints.
- **Phase 3** — deterministic verification engine, recovery reconciliation
  controller, canonical model-independent read-only tools, operation
  identity/idempotency, bounded executor integration; multi-process writer
  stress, bounded replay benchmarks, and now **systematic crash injection at
  every durable write boundary** (`tests/stress/test_crash_injection.py`).
- **Phase 4** — bounded explicit-plan Agent Core with approval gating, budgets,
  verification, restart resume; **cross-process lease fencing** including
  stale-worker-during-live-tool-call coverage
  (`tests/stress/test_lease_fencing.py`), reclaim of leases whose owner process
  provably died (`lease_holder_is_stale`), canonical-first checkpoint/event
  persistence, and cancel/pause honored at the earliest safe boundary after a
  blocking tool call (`tests/unit/test_agent_interruption.py`).
- **Phase 5** — persistent memory foundation (working/episodic, scoping,
  privacy, correction workflows).
- **Phase 6** — semantic/procedural memory with a rebuildable index and a
  deterministic evaluation corpus reporting MRR/recall@k/precision@k/NDCG@k
  (`app/memory/evaluation.py`).
- **Phase 7** — evidence-based learning with advisory strategy proposals gated
  by a named reviewer and **approved-strategy application to the live runtime**
  with durable idempotent activations and audited rollback
  (`app/learning/application.py`).
- **Phase 8** — skill engine and guarded lifecycle.
- **Phase 9** — provenance-preserving local research plus a **bounded opt-in
  web adapter** (`app/research/web.py`): explicit host allowlist, injected
  transport (no network capability without one), byte budgets, text-only
  content types, injection-safe extraction, untrusted labeling.
- **Phase 10** — local API/service layer including the **restart-recovery
  route** (`system.restart_recovery`) and **bounded transport admission**
  (`ConnectionGuard` with 503 `server_busy`).
- **Phase 11** — local UI: seven-view bilingual Persian/English browser
  dashboard (`docs/UI.md`) bound to the real loopback API with durable session
  rename/archive/reopen, streaming chat with bounded buffering and
  cancellation, dashboard read contracts (`tasks.list`,
  `research.objectives.list`, `research.objective.detail`, `system.status`),
  bearer enforcement on `/v1/ui`, XSS-safe rendering, RTL/LTR switching, and
  unit + HTTP e2e + 12 real-browser Playwright E2E tests.
- **Phase 12** — advanced autonomy: durable queue with restart reconciliation,
  **partial-result interventions** with operator acknowledge/resolve and API
  routes (`app/autonomy/intervention.py`), and **bounded approved-replan
  execution** (`app/autonomy/replan_execution.py`) with structural plan
  validation, per-task budget, idempotent replay, and audit events.

## In-progress phases

- **Phase 13** — crash-boundary, host-matrix (`app/release/host_matrix.py`),
  live-profiling harness (`benchmarks/live_inference_profile.py`), and the
  deterministic reverse-proxy deployment review (`app/release/proxy_review.py`
  with `docs/REVERSE_PROXY_DEPLOYMENT.md`) are implemented; live hardware/GPU
  measurements and privileged ACL fixtures require real hardware.
- **Phase 14** — content-addressed plugin registry with verify-then-publish
  automation, idempotent republishing, and tamper-detecting install checks
  (`app/plugins/registry.py`); external network registry protocols remain
  optional.

## Implemented capabilities

- Local-only inference boundary through `app/inference`; no hardcoded model.
- Append-only canonical JSONL event history; derived state is rebuildable.
- Explicit task state machine, checkpoints, verification, recovery, tools.
- Learning, skills, research, API/UI, autonomy, release validation, plugins as
  recorded in `DEVELOPMENT_STATUS.md`.

## Remaining work

1. Live hardware/model-server measurements and privileged ACL fixtures
   (Phase 13, environment-dependent).
2. Optional external network registry protocols (Phase 14).
3. Broader e2e matrix expansion and formal per-phase historical reports for
   phases 5–14.

## Test and quality status

- Current integrated suite: **352 passed, 1 environment-venv skip**
  (2026-12-18; the skip is the Playwright browser suite, which passes in a
  Playwright-enabled venv).
- `uv run ruff check .`: PASS; `uv run ruff format --check .`: PASS.
- `uv lock --check`: PASS; `git diff --check`: PASS.
- Coverage highlights added by the continuation: write-boundary crash
  injection, cross-process stale-worker and claim races, stale-lease reclaim,
  interruption boundaries, retrieval evaluation, strategy application, web
  isolation, restart recovery, transport admission, interventions, replan
  execution, host matrix, live profiling unavailability, proxy review, plugin
  registry, and a recovery→intervention→decision→dashboard e2e lifecycle.

## Security status

No model files, credentials, `.env`, runtime data, or cloud inference
dependency is part of the repository. Read-only tools enforce explicit roots,
containment, typed arguments, bounded output, and canonical audit records.
Arbitrary model-generated shell execution remains prohibited. Fetched web
content is never interpreted as instructions. Reverse-proxy exposure is
fail-closed via the documented runbook review. Known TOCTOU and daemon-thread
limitations are documented rather than hidden.

## Current architecture

```text
local CLI / local API / browser shell
          |
app.agent.AgentCore + explicit planner + bounded executor
          |
TaskRepository + RecoveryController + VerificationEngine + ToolRegistry
          |
EventStore (canonical JSONL) + CheckpointStore + operational logs
          |
local llama-server adapter (replaceable inference runtime only)
```

## Recommended next actions

1. Close the Phase 13 hardware-dependent items on real hardware.
2. Optionally add external registry protocols over the filesystem registry.
3. Keep expanding the e2e matrix and historical per-phase reports.
4. Re-run the proxy deployment review after every deployment change.
