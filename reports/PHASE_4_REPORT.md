# Amir AI — Phase 4 Bounded Execution Slice Report

**Report date:** 2026-12-17
**Repository:** `D:\amirwopi-ai`
**Branch:** `main`
**Scope:** explicit-plan Agent Core, operation identity, bounded execution, restart replay prevention

## Executive summary

This slice composes the verified persistence, task, recovery, verification, and read-only tool boundaries into a real bounded execution path. It does not claim a complete autonomous agent: provider-driven intent analysis/planning, ownership leases, process-isolated timeout enforcement, memory, API, UI, and advanced autonomy remain future work.

The implementation is local-first and model-independent. An explicit application-owned plan is validated before execution; only registered permitted tools can run; each step receives deterministic operation and idempotency identity; checkpoints and canonical JSONL events record boundaries; successful logical operations are not blindly repeated after restart; verification is independent of model claims; cancellation and cooperative pause are supported.

## Implemented components

- `app/agent/contracts.py`: typed budgets, plans, steps, errors, intent/planning result contracts, and checkpoint/tool compatibility helpers.
- `app/agent/planner.py`: explicit plan parsing, DAG validation, dependency validation, tool argument validation, and fail-closed rejection.
- `app/agent/policy.py`: read-only permission/risk policy and budget checks.
- `app/agent/executor.py`: bounded explicit-plan execution using `asyncio.to_thread` for blocking tool/persistence/verification calls; task lifecycle transitions; step events; checkpoints; verification; budget enforcement; replay handling.
- `app/agent/core.py`: task submission, provider preparation, clarification continuation, validated provider-driven run, resume, cooperative pause, and cancellation facade.
- `app/agent/control.py`: cooperative control token and ownership value object.
- `app/execution_identity.py`: deterministic operation IDs, canonical idempotency keys, and conservative boundary classification.
- Existing task/tool/checkpoint contracts now persist operation metadata and the explicit `REQUIRES_RECONCILIATION` lifecycle state.

## Consistency and recovery rules

1. A logical step's idempotency key is derived from task, plan, step, and canonical arguments; retry attempt number does not change it.
2. An operation ID is attempt-scoped and includes task, plan, step, and attempt number.
3. The pre-step boundary records `task.step_started` and an active checkpoint with operation metadata.
4. Tool audit events include operation and idempotency metadata.
5. The post-step boundary records `task.step_completed` and a checkpoint with completed output, operation ID, and idempotency key.
6. If canonical history or the checkpoint proves a successful logical operation, the executor reuses persisted output and does not invoke the tool again.
7. A checkpoint/event mismatch remains a reconciliation issue; the system does not silently repair or claim success.
8. Interrupted uncertain work remains eligible for human reconciliation; recovery does not infer success from a checkpoint alone.

## Verification evidence

- Full suite: **85 passed**, 0 failed, 0 skipped.
- Ruff check: passed.
- Ruff format check: passed.
- Dependency compatibility: 21 packages passed `uv pip check`.
- Lock validation: passed.
- `git diff --check`: passed.
- Disk-backed restart regression confirms one tool invocation for a successful logical operation after service reconstruction.
- Invalid DAG/contract and budget tests confirm fail-closed behavior before unauthorized tool execution.
- Cancellation test confirms pending work is not started after cancellation.

## Explicit limitations

- Provider-driven preparation now performs capability-gated intent analysis, clarification continuation, approval gating, and structured JSON plan validation before end-to-end execution.
- `ControlToken` is cooperative and in-process; durable ownership lease enforcement is not complete.
- Tool timeout behavior still depends on the existing daemon-thread/cooperative deadline implementation; process isolation is future hardening.
- Checkpoint and event writes remain separate durable operations. Recovery detects boundary mismatch rather than providing a cross-file transaction.
- Multi-process JSONL writer stress and a bounded replay benchmark are verified. Crash injection at every write boundary, disk-failure simulation, cross-process lease stress, and large-history performance tests remain outstanding.
- The current executor covers explicit registered read-only tool plans; write, network, destructive, and external-side-effect tools remain unavailable by policy.
- Persistent memory is now available in `app/memory/`; episodic derivation is separately documented as a Phase 5 capability.

## Status

- Bounded explicit-plan execution slice: **implemented and verified**.
- Complete Phase 4 autonomous Agent Core: **not complete**.
- Next work: structured provider boundary, stronger leases/control semantics, process-level reliability tests, then persistent memory.
