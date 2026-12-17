"""Engine that evaluates verification rules with explicit budgets and provenance."""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..persistence import EventStore
from .budget import BudgetTracker
from .errors import BudgetExceededError, PathBoundaryError
from .models import (
    VERIFICATION_ENGINE_NAME,
    VERIFICATION_ENGINE_VERSION,
    VerificationBudget,
    VerificationEvidence,
    VerificationProvenance,
    VerificationResult,
    VerificationRule,
    VerificationStatus,
    parse_rule,
)
from .process import ProcessRunner
from .rules import EvaluationContext, RuleOutcome, evaluate_rule


class VerificationEngine:
    """Deterministic, provider-independent rule evaluator.

    The engine never launches processes unless a ``ProcessRunner`` is explicitly
    injected. Each ``verify`` call gets its own budget; ``verify_all`` shares one
    deadline and read-byte allowance across the whole batch.
    """

    def __init__(
        self,
        workspace_root: str | Path,
        *,
        runner: ProcessRunner | None = None,
        budget: VerificationBudget | None = None,
        events: EventStore | None = None,
    ) -> None:
        if runner is not None and not callable(getattr(runner, "run", None)):
            raise TypeError("runner must implement run(request) -> ProcessResult")
        self.workspace_root = Path(workspace_root).resolve()
        self.runner = runner
        self.budget = budget or VerificationBudget()
        self.events = events

    def verify(
        self,
        rule: VerificationRule | Mapping[str, Any],
        *,
        inputs: Mapping[str, Any] | None = None,
        task_id: str | None = None,
        correlation_id: str | None = None,
        session_id: str | None = None,
    ) -> VerificationResult:
        """Evaluate a single rule under a fresh budget."""

        return self.verify_all(
            [rule],
            inputs=inputs,
            task_id=task_id,
            correlation_id=correlation_id,
            session_id=session_id,
        )[0]

    def verify_all(
        self,
        rules: Iterable[VerificationRule | Mapping[str, Any]],
        *,
        inputs: Mapping[str, Any] | None = None,
        task_id: str | None = None,
        correlation_id: str | None = None,
        session_id: str | None = None,
    ) -> list[VerificationResult]:
        """Validate all rules up front, then evaluate them in order under one budget."""

        parsed_rules = [parse_rule(rule) for rule in rules]
        tracker = BudgetTracker(self.budget)
        inputs_snapshot = dict(inputs) if inputs else {}
        runner_name = type(self.runner).__name__ if self.runner is not None else None
        results: list[VerificationResult] = []

        for rule in parsed_rules:
            started_at = datetime.now(UTC)
            started = time.perf_counter()
            provenance = VerificationProvenance(
                verifier=VERIFICATION_ENGINE_NAME,
                verifier_version=VERIFICATION_ENGINE_VERSION,
                rule_id=rule.rule_id,
                rule_kind=rule.kind,
                evaluated_at=started_at,
                workspace_root=str(self.workspace_root),
                runner=runner_name,
            )
            outcome = self._evaluate(rule, tracker, inputs_snapshot)
            finished_at = datetime.now(UTC)
            duration_ms = max(0.0, (time.perf_counter() - started) * 1000)
            result = VerificationResult(
                rule_id=rule.rule_id,
                rule_kind=rule.kind,
                status=outcome.status,
                summary=outcome.summary,
                evidence=outcome.evidence,
                provenance=provenance,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=duration_ms,
            )
            results.append(result)
            if self.events is not None:
                self.events.append_event(
                    event_type="task.verification_recorded",
                    task_id=task_id,
                    correlation_id=correlation_id,
                    session_id=session_id,
                    provenance="verification_engine",
                    payload={
                        "result_id": result.result_id,
                        "rule_id": result.rule_id,
                        "rule_kind": result.rule_kind,
                        "status": result.status.value,
                        "summary": result.summary,
                        "evidence_ids": [item.evidence_id for item in result.evidence],
                        "provenance": result.provenance.model_dump(mode="json"),
                        "duration_ms": result.duration_ms,
                    },
                )
        return results

    def _evaluate(
        self,
        rule: VerificationRule,
        tracker: BudgetTracker,
        inputs: dict[str, Any],
    ) -> RuleOutcome:
        context = EvaluationContext(
            workspace_root=self.workspace_root,
            tracker=tracker,
            runner=self.runner,
            inputs=inputs,
        )
        try:
            tracker.check_time()
            return evaluate_rule(rule, context)
        except BudgetExceededError as exc:
            return RuleOutcome(
                VerificationStatus.INCONCLUSIVE,
                f"verification budget exceeded: {exc.limit}",
                [
                    VerificationEvidence(
                        kind="budget",
                        source=rule.rule_id,
                        summary=f"budget exhausted: {exc.limit}",
                        data={"limit": exc.limit, "detail": _clip(str(exc))},
                    )
                ],
            )
        except PathBoundaryError as exc:
            return RuleOutcome(
                VerificationStatus.ERROR,
                "target path escapes workspace root",
                [
                    VerificationEvidence(
                        kind="error",
                        source=rule.rule_id,
                        summary="path boundary violation",
                        data={
                            "reason": "path_outside_workspace",
                            "detail": _clip(str(exc)),
                        },
                    )
                ],
            )
        except Exception as exc:  # noqa: BLE001 - verification must return typed errors
            return RuleOutcome(
                VerificationStatus.ERROR,
                f"verification error: {type(exc).__name__}",
                [
                    VerificationEvidence(
                        kind="error",
                        source=rule.rule_id,
                        summary="unexpected verification error",
                        data={
                            "reason": "exception",
                            "error_type": type(exc).__name__,
                            "detail": _clip(str(exc)),
                        },
                    )
                ],
            )


def _clip(value: str, limit: int = 240) -> str:
    if len(value) <= limit:
        return value
    return f"{value[:limit]}...[truncated]"
