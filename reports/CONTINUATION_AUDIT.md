# Continuation Audit — Amir AI

**Audit date:** 2026-12-18
**Repository state inspected:** `main` at `c8370de` (`feat: publish deterministic plugin bundles`)
**Working tree at audit start:** user changes present in `app/agent/executor.py`, `app/tasks/__init__.py`, `app/tasks/checkpoints.py`, `tests/stress/test_multiprocess_persistence.py`, `memory-bank/activeContext.md`, plus untracked `.test-tmp/`. These are preserved; the code/test edits already present add checkpoint lease claiming and a process race test.
**Audit baseline test result:** `uv run pytest -q` — **223 passed**. **After the lease-fencing implementation:** `uv run pytest -q` — **225 passed**; focused ownership/persistence regression tests — **5 passed**.

## Executive finding

The source tree is materially ahead of the historical state in `reports/PROJECT_STATUS.md`, `reports/PHASE_3_REPORT.md`, and older portions of `README.md`/`TOOL_SECURITY.md`. It contains working foundations for memory, learning evidence, skills, local research, API/UI, autonomy, release validation, and declarative plugins. These remain partial products, not a fully integrated autonomous agent. The continuation implemented Phase 4 cross-process checkpoint claim and owner/lease-ID/expiry-fenced writes under the JSONL event lock, with typed ownership failure that does not mutate task status. Active-tool stale-worker and process-crash/recovery cases still need more end-to-end coverage.

## Verified capability inventory

| Area | Actual state | Classification | Evidence and gap |
|---|---|---|---|
| Inference | Provider protocol and llama.cpp adapter; configured model is discovered/validated; no cloud fallback | `MODEL_ADAPTER_DEPENDENT` | `app/inference/base.py:ModelProvider`, `app/inference/llama_cpp.py:LlamaCppProvider`; model-specific operational examples/aliases remain in README/docs only, not Agent Core logic. |
| Intent analysis | Typed, structured JSON request/response validation, clarification handling and capability gate; needs provider | `MODEL_CAPABILITY_DEPENDENT` | `app/agent/analyzer.py:TaskAnalyzer.analyze`; no deterministic natural-language intent parser is claimed. |
| Task classification | No separate application-owned classification subsystem; limited `supported`/clarification fields come from provider analysis | `MODEL_CAPABILITY_DEPENDENT` / `NOT_IMPLEMENTED` | `app/agent/contracts.py:IntentAnalysisResult`; no durable typed classification taxonomy found. |
| Decomposition/planning | Explicit plans can run deterministically; provider JSON plan path validates tool schemas, dependencies and budgets | Explicit path `MODEL_INDEPENDENT`; generative path `MODEL_CAPABILITY_DEPENDENT` | `app/agent/planner.py:StructuredPlanner.validate`, `plan_from_provider`; provider output remains untrusted and cannot authorize itself. |
| Plan validation/dependency resolution | Deterministic schema, registry, permission, DAG and policy checks | `MODEL_INDEPENDENT` | `app/agent/planner.py`, `app/agent/policy.py`; planner preserves submitted step order while executor selects dependency-ready steps. |
| Tool selection/arguments | Proposed by explicit plan/provider JSON; canonical registry resolves and validates arguments | Proposal `MODEL_CAPABILITY_DEPENDENT`; authorization/validation `MODEL_INDEPENDENT` | `app/tools/registry.py:ToolRegistry`, `app/agent/planner.py`; only bounded read-only filesystem tools currently registered by default. |
| Permission decisions | Application policy, canonical contracts, approvals and autonomy gates | `MODEL_INDEPENDENT` | `app/agent/policy.py`, `app/autonomy/policy.py`, `app/plugins/integration.py`; no model output is authorization. |
| Execution lifecycle | Durable task state, checkpointing, idempotency, budgets, cancellation/pause, verification and restart/recovery paths; cross-process claim and checkpoint fencing now implemented | `MODEL_INDEPENDENT` | `app/agent/core.py:AgentCore`, `app/agent/executor.py:BoundedExecutor`, `app/tasks/`; crash recovery and live stale-worker races remain insufficiently tested. |
| Verification | Deterministic typed rules and evidence; process verification requires explicit injected runner | `MODEL_INDEPENDENT` | `app/verification/VerificationEngine`, `app/verification/rules.py`; final verification is policy-configurable and must be specified for stronger task guarantees. |
| Recovery | Event/checkpoint reconciliation and conservative escalation; no success inference for uncertain work | `MODEL_INDEPENDENT` | `app/recovery/controller.py:RecoveryController`, `app/agent/core.py:AgentCore.resume`. |
| Memory | Canonical JSONL records, working/episodic/semantic/procedural foundations, scoping/privacy/correction/conflict handling | `MODEL_INDEPENDENT` for storage and deterministic retrieval; semantic embeddings may be adapter dependent | `app/memory/store.py`, `episodic.py`, `semantic.py`, `procedural.py`; retrieval evaluation corpus and broad end-to-end task context integration remain. |
| Learning | Append-only outcome/feedback evidence and deterministic metrics/regression reports | `MODEL_INDEPENDENT` evidence/metrics; advisory strategy proposals and evidence-gated procedure promotion/rollback implemented; approved proposals are not yet applied to the live runtime | `app/learning/store.py`, `app/learning/models.py`, `app/learning/strategy.py`, `app/learning/promotion.py`; no neural-weight training or automatic policy weakening. |
| Skill creation/lifecycle | Versioned lifecycle and guarded DRAFT candidate generation from verified evidence | `MODEL_INDEPENDENT` lifecycle, may use model externally to author content | `app/skills/candidates.py`, `app/skills/store.py`; skill execution integration is limited. |
| Research | Local/project search, provenance/citations, trust/freshness labels and contradiction review | `MODEL_INDEPENDENT` local search; future web research `NOT_IMPLEMENTED` | `app/research/local.py`, `summary.py`, `store.py`; no isolated web adapter. |
| Response generation | No integrated task final-response generator; CLI inference path can return provider text | `MODEL_ADAPTER_DEPENDENT` only for direct chat; Agent Core response path `NOT_IMPLEMENTED` | `app/__main__.py`; `AgentRunResult` provides execution state, not generated user response. |
| API/UI | Typed loopback API and browser dashboard with durable state projections; seven-view bilingual UI bound to the real loopback API; cross-subsystem e2e and real-browser Playwright coverage exist | `MODEL_INDEPENDENT` shell; task submission-to-inference integration partial | `app/api/`, `app/ui/`, `docs/UI.md`; chat execution still requires a configured local `llama-server` (honest unavailable states otherwise). |
| Autonomy/plugins | Durable policy/queue/scheduler/coordination proposal foundations; declarative plugin lifecycle and typed grants | `MODEL_INDEPENDENT` control plane | `app/autonomy/`, `app/plugins/`; autonomous execution and arbitrary plugin code execution are intentionally unavailable. |

## Model-specific coupling

- No hardcoded Qwen dependency or provider-specific business logic was found in Agent Core, memory, learning, skills, tools, task lifecycle, or API/UI.
- Provider-neutral contract is `app/inference/base.py:ModelProvider`; Agent Core consumes that protocol in `app/agent/analyzer.py`, `planner.py`, and `core.py`.
- “OpenAI-compatible” appears as an inference wire-protocol description for llama-server, not as a cloud dependency. No cloud provider or automatic fallback is configured.
- Model aliases for the current machine occur in setup/examples (`README.md`, `docs/TROUBLESHOOTING.md`, `docs/API.md`) and should be treated as local environment examples, not application requirements.
- Existing provider compatibility tests use fakes and normalized responses; no model download or external server was used in this audit. Two genuinely different local GGUF configurations were not tested.

## Integration and reliability gaps

1. **Phase 4 lease fencing (highest priority):** implemented atomic cross-process claim and `save_owned` checkpoint writes, validating owner ID, lease ID, and expiry while holding the event-store lock. Executor-owned checkpoint mutations use fenced writes; lease loss returns a typed ownership error without transitioning task status. Process race, stale-lease, lease-reclaim, and stale-owner preservation tests pass. Task events and checkpoint documents remain independently durable; races during active tool calls and recovery after process crashes still need dedicated end-to-end stress tests. See `app/tasks/checkpoints.py:CheckpointStore.claim`, `save_owned`, `app/agent/executor.py:BoundedExecutor._assert_ownership`, and `tests/unit/test_agent_ownership.py`.
2. **Pause/cancel boundary:** control is cooperative and checked between steps, not while synchronous handlers are running; interruption is not process-level cancellation. See `app/agent/control.py:ControlToken` and `app/agent/executor.py:BoundedExecutor.execute`.
3. **Uncertain operation behavior:** checkpoint/event writes are individually durable, not transactional. Recovery detects divergence, but crash injection at all write boundaries and disk-full simulation are not evidenced by current suite.
4. **No-LLM operation:** task history, memory, diagnostics, verification, recovery and local read-only tool primitives are deterministic; a polished unified no-LLM task workflow/diagnostics UX is not fully integrated. Complex natural-language understanding correctly remains model-dependent.
5. **Memory/learning:** data structures and focused tests exist, and an evidence-gated promotion → rollback workflow now exists (`app/learning/promotion.py`), but retrieval regression datasets and automatic derivation of procedure candidates from evidence are not complete end-to-end.
6. **Cross-subsystem integration:** e2e task/memory/research/UI persistence exists, but live analysis/planning/execution to UI/API, full research integration, and skill usage/learning integration are incomplete.
7. **Security:** arbitrary shell and plugin entrypoint execution remain prohibited; read-only filesystem TOCTOU, optional local API bearer auth, external reverse-proxy origin/CSRF/TLS responsibilities, and limited process resource quotas remain documented risks.
8. **Documentation drift:** `reports/PROJECT_STATUS.md` reports an older baseline and contradicts current code by listing implemented subsystems as missing. `reports/PHASE_3_REPORT.md`, `reports/PHASE_4_REPORT.md`, `README.md`, and `TOOL_SECURITY.md` contain historical/inconsistent status statements. `DEVELOPMENT_STATUS.md` and `TODO.md` are newer but should still be reconciled after verified slices.

## Test inventory and observed evidence

- `tests/unit/`: focused subsystem tests for inference, agent, tools, verification, recovery, persistence, memory, learning, skills, research, API/UI, autonomy, hardening, release and plugins.
- `tests/stress/`: multiprocess JSONL append, replay/resource benchmarks and injected async inference profile.
- `tests/e2e/`: loopback lifecycle, browser lifecycle, and linked task/memory/research/UI persistence lifecycle.
- Audit baseline: **223 passed** (`uv run pytest -q`). After lease-fencing implementation: **225 passed** full suite and **5 passed** focused ownership/persistence regression tests.
- Tests do not establish live hardware/model compatibility, GPU telemetry, all crash boundaries, disk-full behavior, or multi-platform installation.

## Recommended implementation sequence

1. Extend completed cross-process lease fencing with live tool-call stale-worker and process-crash/recovery stress cases; record unresolved operations for reconciliation and never retry uncertain non-repeatable actions.
2. Expand race/crash tests around pause/cancel and checkpoint-event boundaries.
3. Continue reconciling historical project and phase reports with actual modules/tests; current project status and roadmap were updated during this continuation.
4. Add deterministic no-LLM operational flows and capability discovery without pretending generative reasoning is available.
5. Add measured memory retrieval evaluation and wire approved strategy proposals into the runtime behind explicit approval.
6. Integrate task execution, verification, persisted experience, and UI/API status into a complete local lifecycle; retain local-only/provider-neutral inference.
7. Continue Windows disk/resource/security and offline-install validation; do not claim live GPU/model metrics without measurements.

---

## Update — 2026-12-18 (hardening continuation)

This addendum records the second continuation performed the same day. All
items below are implemented and verified; the suite grew from 239 to 323
passing tests with Ruff/format/lock/diff gates green.

### Closure of the integration gaps recorded above

1. **Phase 4 lease fencing (was gap 1):** closed. `tests/stress/test_lease_fencing.py` proves a stale worker loses ownership during a live tool call without recording completion; `tests/stress/test_crash_injection.py` crashes a real child process at every durable write boundary (claim/step/completion event and file writes, torn tails, disk-full) and verifies recovery decisions and restart outcomes; stale leases of provably dead owner processes are reclaimable via `lease_holder_is_stale` (same-host PID liveness proof, Windows-safe); checkpoint/event persistence is now canonical-first (event leads the derived document) under the store lock.
2. **Pause/cancel boundary (was gap 2):** strengthened. Cancel/pause are honored at the earliest safe boundary after a blocking tool call; the completed step is durably recorded first so interrupted work is neither lost nor repeated (`tests/unit/test_agent_interruption.py`).
3. **Uncertain operation behavior (was gap 3):** crash-injection acceptance now covers every write boundary including ENOSPC and torn-tail recovery; outcomes stay conservative (non-repeatable uncertain work is never retried; canonical completion events replay without re-invocation).
4. **Memory/learning (was gap 5):** deterministic retrieval evaluation corpus with MRR/recall/precision/NDCG (`app/memory/evaluation.py`); approved strategy proposals are applied to the live runtime through registered named strategies with fail-closed handling, durable idempotent activations, restart restore, and audited rollback (`app/learning/application.py`).
5. **Cross-subsystem integration (was gap 6):** `tests/e2e/test_recovery_intervention_lifecycle.py` links restart recovery, autonomy interventions, operator decisions, requeue policy, and dashboard projections across a simulated restart; bounded isolated web research (`app/research/web.py`) adds explicit-allowlist networked research with injection-safe extraction; Phase 10 gained the restart-recovery route and bounded transport admission.
6. **Security (was gap 7):** reverse-proxy deployment review is now deterministic (`app/release/proxy_review.py` + `docs/REVERSE_PROXY_DEPLOYMENT.md`) and multi-host validation aggregates typed unavailable states (`app/release/host_matrix.py`); a JSONL `stats()` corrupt-record counting bug was found and fixed.
7. **Documentation drift (was gap 8):** `TODO.md`, `DEVELOPMENT_STATUS.md`, and `reports/PROJECT_STATUS.md` were reconciled with the implemented state in this continuation.

### Honest remainders

Live hardware/GPU model-server measurements, privileged ACL fixtures, richer
browser framework integration, external network registry protocols, and formal
per-phase historical reports for phases 5–14 remain; each is recorded in
`TODO.md` with its phase.

---

## Update — 2026-12-18 (Phase 11 completion)

This addendum records the third continuation, which completed Phase 11
(Local UI). The suite grew from 323 to **352 passing tests** (plus a
1-test skip in venvs without Playwright) with Ruff check/format and
`git diff --check` green; 12 additional real-browser Playwright E2E tests
pass in a Playwright-enabled venv (`tests/browser/test_ui_playwright.py`).

### What was implemented

1. **Browser dashboard integration:** the dependency-free shell became a
   seven-view dashboard (`docs/UI.md`) — chat, tasks, memory, research,
   tools/permissions, system, autonomy/interventions — served as static
   assets with no new runtime dependencies. The API client layer centralizes
   `/v1/ui`, `/v1/dispatch`, and `/v1/stream` calls with timeouts, typed
   error normalization, 401 handling, and a reconnection-aware indicator.
2. **Session contracts:** durable `renamed`/`reopened` events extend
   `UiSessionStore` (newest rename wins; reopen clears the archived state);
   `/v1/ui` now enforces the optional bearer token like the other API
   surfaces (`tests/unit/test_api_ui_auth.py`).
3. **Dashboard read contracts:** `tasks.list`, `research.objectives.list`,
   `research.objective.detail`, and `system.status` expose existing canonical
   state without new write paths; `Task.session_id` is projected from the
   canonical created event; an optional `pause_provider` reports real global
   pause state and stays honestly unavailable otherwise.
4. **Streaming chat:** incremental NDJSON parsing with bounded buffering and
   sequence deduplication; cancel via `AbortController`; failed/interrupted
   streams are marked explicitly and never append fabricated assistant turns;
   completed streams are persisted through the durable session store and
   reconciled against canonical state.
5. **Localization and UX:** centralized EN/FA dictionaries, persisted
   language preference, full RTL/LTR switching, responsive no-overflow
   layouts verified in Chromium at 375px in both directions, visible focus,
   and keyboard send/cancel.

### Honest remainders

Chat task execution still requires a configured local `llama-server`
(the UI shows explicit unavailable/error states otherwise); task submission
from the chat box is not implemented and remains an Agent Core integration
item; live hardware measurements, privileged ACL fixtures, external network
registry protocols, and formal per-phase historical reports remain recorded
in `TODO.md`.
