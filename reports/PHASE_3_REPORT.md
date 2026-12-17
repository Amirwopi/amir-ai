# Amir AI — Phase 3 Engineering Report

**Report date:** 2026-12-17
**Repository:** `D:\amirwopi-ai`
**Branch:** `main`
**Remote baseline before Phase 3:** `a17ab188dc3384600baaa809f721ba4fd7ce9a50`
**Phase status:** CORE + EXECUTION HARDENING VERIFIED; STRESS REMAINS

> Historical note: the original Phase 3 report described the pre-executor 77-test state. The bounded execution/idempotency follow-up is recorded in `reports/PHASE_4_REPORT.md`.

## 1. Executive summary

Phase 3 transforms the Phase 2 durability primitives into a reliable execution boundary. Three application-owned subsystems are implemented without adding cloud inference, model-specific coupling, SQLite, or arbitrary command execution:

1. A deterministic provider-independent verification engine.
2. A restart recovery reconciliation controller for task events and checkpoints.
3. Canonical model-independent action contracts and an audited read-only filesystem registry.

The original Phase 3 integrated suite contained **77 passing tests**. The follow-up bounded execution slice adds operation identity/idempotency and Agent Core coverage; the current full suite contains **85 passing tests**. See `reports/PHASE_4_REPORT.md` for the follow-up scope.

The core Phase 3 implementation is tested and compatible with the Phase 1/2 foundation. The entire Phase 3 roadmap is intentionally **not** marked complete because operation idempotency, executor integration, process-level crash/stress testing, and performance benchmarks remain. These are prerequisites for claiming reliable autonomous execution, not documentation-only omissions.

## 2. Architecture implemented

### Verification engine — IMPLEMENTED / TESTED

`app/verification/` provides typed rule contracts and `VerificationEngine`. It supports:

- `PASS`, `FAIL`, `INCONCLUSIVE`, and `ERROR` statuses;
- structured `VerificationEvidence` and `VerificationProvenance`;
- file existence, UTF-8 content, cryptographic hash, and directory structure checks;
- JSON/TOML parsing, root-type, JSON Pointer, and expected-value checks;
- expected output comparisons from supplied inputs;
- process exit-code checks only through an explicitly injected runner;
- shared monotonic timeout and byte-read budgets;
- path boundary validation and evidence for failures.

The engine never trusts an LLM declaration of success and never starts a process by default. `AllowlistedSubprocessRunner` is opt-in, requires an executable allowlist, uses argument arrays and `shell=False`, and returns typed process results.

When supplied an `EventStore`, each result emits `task.verification_recorded` with result ID, rule metadata, status, evidence IDs, provenance, and task/correlation/session context. The verification package uses a relative persistence import and does not depend on task orchestration or llama.cpp.

### Recovery controller — IMPLEMENTED / TESTED

`app/recovery/RecoveryController` inspects canonical event history and checkpoint files after restart. It supports:

- dry-run, read-only reconciliation;
- task history replay and invalid-history reporting;
- missing, orphaned, corrupt, duplicate, and boundary-mismatched checkpoint detection;
- interrupted `RUNNING`, `VERIFYING`, and `RECOVERING` task detection;
- repeatable restart and pending resume classification;
- human reconciliation for uncertain non-repeatable operations and integrity problems;
- safe direct checkpoint-directory scanning that ignores unsafe entries and symlink escapes;
- `task.recovery_attempted` events in non-dry-run mode.

The controller deliberately reports decisions rather than mutating task state or executing steps. This prevents a restart inspection from silently claiming that an uncertain operation succeeded.

### Canonical tool contracts and registry — IMPLEMENTED / TESTED

`app/tools/contracts.py` defines model-independent versioned contracts for names, argument/result Pydantic models, declared errors, permissions, risk, approval requirements, timeouts, output limits, and correlation metadata. `ToolCallRequest` is independent of llama.cpp or any provider tool-call syntax.

`ToolRegistry` provides deterministic discovery, version resolution, typed argument validation, read-only policy enforcement, timeout/output bounds, typed errors, and exactly one `tool.invocation` canonical event per invocation, including unknown, malformed, failed, and timed-out calls. Audit payloads redact sensitive arguments and retain result keys rather than raw result payloads.

`app/tools/filesystem.py` provides:

- `filesystem.list_directory`;
- `filesystem.file_metadata`;
- `filesystem.read_text_file`.

All are restricted to explicit existing allowed roots, reject traversal and outside absolute paths, check resolved symlink containment, and enforce bounded output/reading behavior. No shell or arbitrary process tool is registered.

## 3. Verification matrix

| Component | Status | Evidence | Remaining work |
|---|---|---|---|
| Verification contracts | IMPLEMENTED / TESTED | Typed Pydantic rules and round-trip tests | Add executor plan integration |
| Deterministic rules | IMPLEMENTED / TESTED | 18 focused tests across all rule families | Add larger-file/performance cases |
| Verification event history | IMPLEMENTED / TESTED | Cross-subsystem JSONL integration test | Add event idempotency/operation IDs |
| Recovery reconciliation | IMPLEMENTED / TESTED | 14 disk-backed tests | Apply decisions through bounded executor |
| Checkpoint boundary handling | IMPLEMENTED / TESTED | Missing/orphan/corrupt/mismatch cases | Crash injection for every write ordering |
| Canonical tool contracts | IMPLEMENTED / TESTED | Discovery, schema, permission, error tests | Add approval layer for future non-read-only registry |
| Read-only filesystem tools | IMPLEMENTED / TESTED | 14 focused tests including symlink/traversal | Reduce Windows TOCTOU exposure where possible |
| Tool audit events | IMPLEMENTED / TESTED | Success/failure/audit correlation tests | Add operation idempotency and audit durability stress |
| Bounded Agent Core/executor | IMPLEMENTED / TESTED for explicit plans | `app/agent/` tests and disk-backed restart regression | Add provider-driven planning, leases, and stress |
| Persistent memory | NOT IMPLEMENTED | No memory subsystem exists | Later phase |

## 4. Quality gate

Executed after integration and documentation updates:

```text
uv run pytest
=> 77 passed in 1.87s; 0 failed; 0 skipped

uv run ruff check .
=> All checks passed!

uv run ruff format --check .
=> 42 files already formatted

uv run uv pip check --python .venv\Scripts\python.exe
=> Checked 21 packages; all installed packages are compatible

uv lock --check
=> Resolved 21 packages

git diff --check
=> no output; success
```

Focused evidence:

- `tests/unit/test_verification.py`: 18 passed.
- `tests/unit/test_recovery.py`: 14 passed.
- `tests/unit/test_tools.py`: 14 passed.
- `tests/unit/test_phase3_integration.py`: 2 passed.

## 5. Reliability and security review

### Positive guarantees

- Verification outcomes are independent of model claims.
- Process execution is opt-in and allowlisted; no implicit shell execution exists.
- Tool actions require canonical contracts, typed arguments, explicit read-only permissions, and bounded limits.
- Every tool invocation is audited in canonical JSONL, including rejected calls.
- Verification results and tool audit records preserve task/correlation context.
- Recovery is dry-run by default and escalates uncertain non-repeatable operations.
- Recovery checks both event history and checkpoint documents instead of trusting a mutable snapshot.
- Filesystem tools reject tested traversal, outside absolute paths, and symlink escapes.
- No secrets, model files, runtime data, or cloud inference dependencies were added.

### Known risks

1. Checkpoint replacement and checkpoint-event append are separate durable operations. Recovery detects mismatches but does not implement a cross-file transaction.
2. Operation IDs and idempotency keys now span the bounded explicit-plan executor; broader future action types and process-level crash stress remain.
3. Tool timeout enforcement uses a daemon thread. A handler that ignores `ToolContext.check_deadline()` may remain alive after the registry returns timeout; process isolation is future work.
4. Filesystem resolution has a local TOCTOU window between containment checks and the subsequent operation, particularly on Windows. The design avoids claiming complete adversarial race protection.
5. Event replay remains linear and has not been benchmarked under large histories.
6. No process-level crash, disk-full, multi-writer stress, or performance benchmark suite exists yet.

## 6. Changed files

### New implementation

- `app/verification/__init__.py`
- `app/verification/models.py`
- `app/verification/errors.py`
- `app/verification/budget.py`
- `app/verification/rules.py`
- `app/verification/process.py`
- `app/verification/engine.py`
- `app/recovery/__init__.py`
- `app/recovery/models.py`
- `app/recovery/controller.py`
- `app/tools/__init__.py`
- `app/tools/contracts.py`
- `app/tools/registry.py`
- `app/tools/filesystem.py`

### New tests

- `tests/unit/test_verification.py`
- `tests/unit/test_recovery.py`
- `tests/unit/test_tools.py`
- `tests/unit/test_phase3_integration.py`

### Updated documentation

- `TODO.md`
- `DEVELOPMENT_STATUS.md`
- `IMPLEMENTATION_PLAN.md`
- `CHANGELOG.md`
- `TESTING.md`
- `docs/ARCHITECTURE.md`
- `reports/PROJECT_STATUS.md`
- `reports/PHASE_3_REPORT.md`

No existing Phase 2 report, inference adapter, model file, credential, or runtime data was deleted or modified.

## 7. Recommended next phase

### Phase 4 — bounded Agent Core, planner, and executor

Phase 3 should be followed by the execution layer, not memory or UI. The system now has the necessary safety boundaries: typed tasks, durable checkpoints, deterministic verification, recovery decisions, and audited read-only actions. The next step is to compose them into a bounded controller that can submit, plan, execute, verify, pause, resume, cancel, and recover tasks without unbounded loops or model-specific assumptions.

Before or as the first Phase 4 slice, add:

1. operation IDs and idempotency keys to step/action contracts;
2. explicit consistency rules for checkpoint/event ordering;
3. a bounded execution policy with iteration, time, tool-call, and output budgets;
4. executor integration for verification evidence and tool audit events;
5. process-level crash/restart tests and replay benchmarks.

Acceptance criteria for the next phase:

- A task plan is validated before execution.
- Every step has an operation identity and checkpoint boundary.
- Only registered permitted tools can be invoked.
- Each relevant action has independent verification evidence.
- Uncertain non-repeatable outcomes stop for reconciliation.
- Execution survives restart without blind duplication.
- Pause, cancellation, timeout, and iteration limits are tested.
- Existing 77 tests remain green.

## 8. Final status

- **Phase 3 core implementation:** COMPLETE for verification, reconciliation, and read-only tool-boundary scope.
- **Phase 3 full roadmap:** PARTIAL; hardening and executor integration remain.
- **Quality gate:** PASS.
- **Security review:** PASS for implemented scope; known TOCTOU/thread risks documented.
- **Working tree before release:** dirty with only Phase 3 implementation, tests, roadmap, and reports; final staging audit required.
- **Commit/push:** pending final audit and release operation.
