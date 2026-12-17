"""Fail-closed validation for application-owned execution plans."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.tools import ToolRegistry

from .contracts import AgentBudgets, AgentError, AgentErrorCode, ExecutionPlan


class PlanValidationError(ValueError):
    """An explicit plan cannot be safely executed."""

    def __init__(self, error: AgentError) -> None:
        self.error = error
        super().__init__(error.message)


class StructuredPlanner:
    """Validate explicit plans; model-driven planning is intentionally opt-in later."""

    def validate(
        self,
        plan: ExecutionPlan,
        *,
        task_id: str,
        registry: ToolRegistry,
        budgets: AgentBudgets,
    ) -> ExecutionPlan:
        if plan.objective.strip() == "":
            raise PlanValidationError(
                AgentError(code=AgentErrorCode.INVALID_PLAN, message="plan objective is empty")
            )
        if len(plan.steps) > budgets.max_steps:
            raise PlanValidationError(
                AgentError(
                    code=AgentErrorCode.BUDGET_EXCEEDED,
                    message="plan contains more steps than the execution budget",
                )
            )
        step_ids = [step.step_id for step in plan.steps]
        if len(set(step_ids)) != len(step_ids):
            raise PlanValidationError(
                AgentError(code=AgentErrorCode.INVALID_PLAN, message="plan step IDs must be unique")
            )
        if plan.metadata.get("task_id", task_id) != task_id:
            raise PlanValidationError(
                AgentError(code=AgentErrorCode.INVALID_PLAN, message="plan task identity mismatch")
            )
        known = set(step_ids)
        for step in plan.steps:
            if any(dependency not in known for dependency in step.depends_on):
                raise PlanValidationError(
                    AgentError(
                        code=AgentErrorCode.INVALID_DAG,
                        message=f"step {step.step_id} has an unknown dependency",
                        step_id=step.step_id,
                    )
                )
            try:
                descriptor = registry.validate_arguments(
                    step.tool_name, step.arguments, step.tool_version
                )
            except Exception as exc:
                raise PlanValidationError(
                    AgentError(
                        code=AgentErrorCode.INVALID_PLAN,
                        message=f"tool contract validation failed for {step.step_id}",
                        step_id=step.step_id,
                        details={"error_type": type(exc).__name__},
                    )
                ) from exc
            required = set(step.required_permissions)
            if not required.issubset(set(descriptor.permissions)):
                raise PlanValidationError(
                    AgentError(
                        code=AgentErrorCode.TOOL_NOT_ALLOWED,
                        message=f"step {step.step_id} requests undeclared permissions",
                        step_id=step.step_id,
                    )
                )
        self._assert_acyclic(plan.steps)
        return plan

    @staticmethod
    def _assert_acyclic(steps: Sequence[Any]) -> None:
        dependencies = {step.step_id: set(step.depends_on) for step in steps}
        resolved: set[str] = set()
        while dependencies:
            ready = [step_id for step_id, deps in dependencies.items() if not deps - resolved]
            if not ready:
                raise PlanValidationError(
                    AgentError(code=AgentErrorCode.INVALID_DAG, message="plan contains a cycle")
                )
            resolved.update(ready)
            for step_id in ready:
                del dependencies[step_id]

    def parse_explicit(self, payload: Mapping[str, Any]) -> ExecutionPlan:
        try:
            return ExecutionPlan.model_validate(payload)
        except Exception as exc:
            raise PlanValidationError(
                AgentError(code=AgentErrorCode.INVALID_PLAN, message="invalid explicit plan")
            ) from exc
