"""Approved strategy application to a live runtime, end to end.

Drives the full chain the roadmap requires: recorded evidence -> advisory
proposal -> named-reviewer approval -> activation of a real registered runtime
strategy -> durable, audited, idempotent activation -> restart restore ->
audited rollback. The activation callbacks mutate real application-owned
configuration objects to prove the runtime actually changes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.learning import (
    LearningEvidence,
    LearningStore,
    OutcomeLabel,
    StrategyAdvisor,
    StrategyApplier,
    StrategyArea,
    StrategyNotApprovedError,
    StrategyRegistration,
    UnknownStrategyError,
)
from app.persistence import EventStore


def _evidence(task_id: str, strategy: str, *, succeeded: bool, seconds: float) -> LearningEvidence:
    return LearningEvidence(
        task_id=task_id,
        objective="demo objective",
        outcome=OutcomeLabel.SUCCESS if succeeded else OutcomeLabel.FAILURE,
        duration_seconds=seconds,
        steps_planned=3,
        steps_completed=3 if succeeded else 1,
        tool_calls=2,
        verification_calls=1,
        recovery_count=0,
        metadata={"strategies": {"planning": strategy}},
    )


def _advisor(tmp_path: Path) -> StrategyAdvisor:
    learning = LearningStore(tmp_path / "evidence.jsonl")
    for index in range(10):
        learning.record(_evidence(f"base-{index}", "plan-v1", succeeded=True, seconds=4.0))
        learning.record(_evidence(f"cand-{index}", "plan-v2", succeeded=True, seconds=2.0))
    for index in range(3):
        learning.record(_evidence(f"base-fail-{index}", "plan-v1", succeeded=False, seconds=6.0))
        learning.record(_evidence(f"cand-fail-{index}", "plan-v2", succeeded=False, seconds=5.0))
    return StrategyAdvisor(learning, tmp_path / "proposals.jsonl")


class _PlanningRuntime:
    """Stand-in for the application-owned planning configuration."""

    def __init__(self) -> None:
        self.active_strategy = "plan-v1"
        self.activations = 0

    def activate(self, name: str):
        def _activate() -> None:
            self.active_strategy = name
            self.activations += 1

        return _activate


@pytest.fixture()
def runtime() -> _PlanningRuntime:
    return _PlanningRuntime()


def _applier(tmp_path: Path, events: EventStore, runtime: _PlanningRuntime) -> StrategyApplier:
    applier = StrategyApplier(events, tmp_path / "activations.jsonl")
    applier.register(
        StrategyRegistration(
            area=StrategyArea.PLANNING,
            name="plan-v1",
            description="baseline explicit planner profile",
            on_activate=runtime.activate("plan-v1"),
        )
    )
    applier.register(
        StrategyRegistration(
            area=StrategyArea.PLANNING,
            name="plan-v2",
            description="candidate planner profile derived from evidence",
            on_activate=runtime.activate("plan-v2"),
        )
    )
    return applier


def test_approved_proposal_activates_registered_runtime_strategy(tmp_path: Path):
    advisor = _advisor(tmp_path)
    created = advisor.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")
    assert len(created) == 1
    proposal_id = created[0].proposal_id

    events = EventStore(tmp_path / "events.jsonl")
    runtime = _PlanningRuntime()
    applier = _applier(tmp_path, events, runtime)

    with pytest.raises(StrategyNotApprovedError):
        applier.apply_approved(advisor, proposal_id, applier_identity="amir")
    assert runtime.active_strategy == "plan-v1", "rejected application must not mutate runtime"

    advisor.review(proposal_id, approve=True, reviewer="amir", note="verified evidence")
    activation = applier.apply_approved(advisor, proposal_id, applier_identity="amir")

    assert activation.status.value == "active"
    assert activation.to_strategy == "plan-v2"
    assert activation.reviewer == "amir"
    assert runtime.active_strategy == "plan-v2", "approved strategy changed the live runtime"
    assert runtime.activations == 1
    applied = [
        event for event in events.list_records() if event.event_type == "learning.strategy_applied"
    ]
    assert len(applied) == 1
    assert applied[0].payload["proposal_id"] == proposal_id


def test_application_is_idempotent_and_survives_restart(tmp_path: Path):
    advisor = _advisor(tmp_path)
    proposal_id = advisor.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")[0].proposal_id
    advisor.review(proposal_id, approve=True, reviewer="amir")
    events = EventStore(tmp_path / "events.jsonl")
    runtime = _PlanningRuntime()
    applier = _applier(tmp_path, events, runtime)
    first = applier.apply_approved(advisor, proposal_id, applier_identity="amir")

    replayed = applier.apply_approved(advisor, proposal_id, applier_identity="amir")
    assert replayed.record_id == first.record_id
    assert runtime.activations == 1

    # Restart: a fresh applier restores the active strategy from durable records.
    restarted = StrategyApplier(events, tmp_path / "activations.jsonl")
    assert restarted.active(StrategyArea.PLANNING).to_strategy == "plan-v2"
    applied_events = [
        event for event in events.list_records() if event.event_type == "learning.strategy_applied"
    ]
    assert len(applied_events) == 1


def test_unknown_candidate_strategy_is_fail_closed(tmp_path: Path):
    advisor = _advisor(tmp_path)
    proposal_id = advisor.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")[0].proposal_id
    advisor.review(proposal_id, approve=True, reviewer="amir")
    events = EventStore(tmp_path / "events.jsonl")
    runtime = _PlanningRuntime()
    applier = StrategyApplier(events, tmp_path / "activations.jsonl")
    applier.register(
        StrategyRegistration(
            area=StrategyArea.PLANNING,
            name="plan-v1",
            description="baseline",
            on_activate=runtime.activate("plan-v1"),
        )
    )

    with pytest.raises(UnknownStrategyError):
        applier.apply_approved(advisor, proposal_id, applier_identity="amir")

    assert runtime.active_strategy == "plan-v1"
    assert applier.active(StrategyArea.PLANNING) is None
    failed = [
        event
        for event in events.list_records()
        if event.event_type == "learning.strategy_application_failed"
    ]
    assert len(failed) == 0, "an unknown strategy must fail closed without auditing an activation"


def test_failing_activation_callback_leaves_runtime_untouched(tmp_path: Path):
    advisor = _advisor(tmp_path)
    proposal_id = advisor.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")[0].proposal_id
    advisor.review(proposal_id, approve=True, reviewer="amir")
    events = EventStore(tmp_path / "events.jsonl")
    applier = StrategyApplier(events, tmp_path / "activations.jsonl")
    applier.register(
        StrategyRegistration(
            area=StrategyArea.PLANNING,
            name="plan-v2",
            description="candidate that crashes during activation",
            on_activate=_crash,
        )
    )

    with pytest.raises(RuntimeError, match="activation crashed"):
        applier.apply_approved(advisor, proposal_id, applier_identity="amir")

    assert applier.active(StrategyArea.PLANNING) is None
    failed = [
        event
        for event in events.list_records()
        if event.event_type == "learning.strategy_application_failed"
    ]
    assert len(failed) == 1
    applied = [
        event for event in events.list_records() if event.event_type == "learning.strategy_applied"
    ]
    assert applied == []


def _crash() -> None:
    raise RuntimeError("activation crashed")


def test_rollback_reactivates_baseline_through_the_audited_path(tmp_path: Path):
    advisor = _advisor(tmp_path)
    proposal_id = advisor.propose(StrategyArea.PLANNING, baseline_strategy="plan-v1")[0].proposal_id
    advisor.review(proposal_id, approve=True, reviewer="amir")
    events = EventStore(tmp_path / "events.jsonl")
    runtime = _PlanningRuntime()
    applier = _applier(tmp_path, events, runtime)
    applier.apply_approved(advisor, proposal_id, applier_identity="amir")
    assert runtime.active_strategy == "plan-v2"

    rolled = applier.rollback(
        StrategyArea.PLANNING, baseline_strategy="plan-v1", reviewer="operator"
    )

    assert rolled.status.value == "rolled_back"
    assert rolled.from_strategy == "plan-v2"
    assert rolled.to_strategy == "plan-v1"
    assert runtime.active_strategy == "plan-v1"
    assert applier.active(StrategyArea.PLANNING) is None
    rollback_events = [
        event
        for event in events.list_records()
        if event.event_type == "learning.strategy_rolled_back"
    ]
    assert len(rollback_events) == 1
