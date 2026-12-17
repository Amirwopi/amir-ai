"""Bounded execution policy decisions."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.tools import ToolPermission, ToolRegistry, ToolRisk

from .contracts import (
    AgentBudgets,
    AgentError,
    AgentErrorCode,
    BudgetUsage,
    ExecutionPlan,
    PlanStep,
)


class ExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed_permissions: frozenset[ToolPermission] = frozenset({ToolPermission.FILESYSTEM_READ})
    max_risk: ToolRisk = ToolRisk.READ_ONLY
    require_plan_approval: bool = False
    require_final_verification: bool = False


class PolicyDecision(BaseModel):
    allowed: bool
    error: AgentError | None = None


class ExecutionPolicyEvaluator:
    def check_plan(
        self, plan: ExecutionPlan, registry: ToolRegistry, policy: ExecutionPolicy
    ) -> PolicyDecision:
        for step in plan.steps:
            decision = self.check_step(step, registry, policy)
            if not decision.allowed:
                return decision
        return PolicyDecision(allowed=True)

    def check_step(
        self, step: PlanStep, registry: ToolRegistry, policy: ExecutionPolicy
    ) -> PolicyDecision:
        try:
            descriptor = registry.describe(step.tool_name, step.tool_version)
        except Exception as exc:
            return PolicyDecision(
                allowed=False,
                error=AgentError(
                    code=AgentErrorCode.TOOL_NOT_FOUND,
                    message=f"tool unavailable for step {step.step_id}",
                    step_id=step.step_id,
                    details={"error_type": type(exc).__name__},
                ),
            )
        permissions = set(descriptor.permissions)
        if not permissions.issubset(policy.allowed_permissions):
            return PolicyDecision(
                allowed=False,
                error=AgentError(
                    code=AgentErrorCode.TOOL_NOT_ALLOWED,
                    message=f"permissions denied for step {step.step_id}",
                    step_id=step.step_id,
                ),
            )
        if descriptor.risk is not policy.max_risk:
            return PolicyDecision(
                allowed=False,
                error=AgentError(
                    code=AgentErrorCode.TOOL_NOT_ALLOWED,
                    message=f"risk denied for step {step.step_id}",
                    step_id=step.step_id,
                ),
            )
        return PolicyDecision(allowed=True)

    def check_budget(self, usage: BudgetUsage, budgets: AgentBudgets) -> PolicyDecision:
        if usage.tool_calls >= budgets.max_tool_calls:
            return PolicyDecision(
                allowed=False,
                error=AgentError(
                    code=AgentErrorCode.BUDGET_EXCEEDED, message="tool-call budget exceeded"
                ),
            )
        if usage.steps_executed >= budgets.max_steps:
            return PolicyDecision(
                allowed=False,
                error=AgentError(
                    code=AgentErrorCode.BUDGET_EXCEEDED, message="step budget exceeded"
                ),
            )
        return PolicyDecision(allowed=True)
