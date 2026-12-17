"""Fail-closed validation for application-owned execution plans."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from app.inference import ChatMessage, ModelProvider
from app.tools import ToolRegistry

from .contracts import (
    AgentBudgets,
    AgentError,
    AgentErrorCode,
    ExecutionPlan,
    IntentAnalysisResult,
    PlanningResult,
)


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

    async def plan_from_provider(
        self,
        task_id: str,
        analysis: IntentAnalysisResult,
        *,
        provider: ModelProvider,
        registry: ToolRegistry,
        budgets: AgentBudgets,
    ) -> PlanningResult:
        """Request a JSON plan and validate it before it can reach execution."""

        if not analysis.supported or analysis.requires_clarification:
            return PlanningResult(
                succeeded=False,
                source="unsupported",
                error=analysis.error
                or AgentError(
                    code=AgentErrorCode.CLARIFICATION_REQUIRED,
                    message="planning cannot proceed before clarification",
                ),
            )
        if budgets.max_model_calls < 1:
            return PlanningResult(
                succeeded=False,
                source="unsupported",
                error=AgentError(
                    code=AgentErrorCode.BUDGET_EXCEEDED,
                    message="model-call budget does not permit planning",
                ),
            )
        try:
            model = await provider.get_model_info()
        except Exception as exc:
            return PlanningResult(
                succeeded=False,
                source="unsupported",
                error=AgentError(
                    code=AgentErrorCode.INFERENCE_FAILED,
                    message="provider model capability lookup failed",
                    details={"error_type": type(exc).__name__},
                ),
            )
        if not model.capabilities.structured_json:
            return PlanningResult(
                succeeded=False,
                source="unsupported",
                error=AgentError(
                    code=AgentErrorCode.UNSUPPORTED_INFERENCE_PLANNING,
                    message="selected provider/model does not advertise structured JSON capability",
                ),
            )
        descriptors = [descriptor.model_dump(mode="json") for descriptor in registry.list_tools()]
        messages = [
            ChatMessage(
                role="system",
                content=(
                    "Return exactly one JSON execution plan and no markdown. "
                    "Use only listed tools. Never include shell commands. "
                    "The plan schema must contain objective, steps, and metadata; "
                    "each step requires step_id, tool_name, arguments, and depends_on."
                ),
            ),
            ChatMessage(
                role="user",
                content=json.dumps(
                    {
                        "task_id": task_id,
                        "objective": analysis.objective,
                        "available_tools": descriptors,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            ),
        ]
        try:
            response = await provider.chat(messages, max_tokens=4_096)
            payload = _parse_json_object(response.content)
            plan = self.parse_explicit(payload)
            plan = self.validate(plan, task_id=task_id, registry=registry, budgets=budgets)
            return PlanningResult(
                succeeded=True,
                source="provider_json",
                plan=plan,
                ordered_step_ids=[step.step_id for step in plan.steps],
            )
        except PlanValidationError as exc:
            return PlanningResult(succeeded=False, source="provider_json", error=exc.error)
        except Exception as exc:
            return PlanningResult(
                succeeded=False,
                source="provider_json",
                error=AgentError(
                    code=AgentErrorCode.INFERENCE_FAILED,
                    message="provider returned an invalid execution plan",
                    details={"error_type": type(exc).__name__},
                ),
            )


def _parse_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(line for line in lines if not line.strip().startswith("``")).strip()
        if text.lower().startswith("json\n"):
            text = text[5:]
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("provider response must be a JSON object")
    return value
