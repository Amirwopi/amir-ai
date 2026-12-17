"""Bounded, fail-closed intent analysis through the provider boundary."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from app.inference import ChatMessage, ModelProvider
from app.tasks import Task

from .contracts import AgentBudgets, AgentError, AgentErrorCode, IntentAnalysisResult


class TaskAnalyzer:
    """Ask a structured-capable provider for intent metadata, never actions."""

    async def analyze(
        self,
        task: Task,
        *,
        provider: ModelProvider,
        budgets: AgentBudgets,
        clarification_answers: Mapping[str, str] | None = None,
    ) -> IntentAnalysisResult:
        if budgets.max_model_calls < 1:
            return self._failure(
                AgentErrorCode.BUDGET_EXCEEDED, "model-call budget does not permit analysis"
            )
        try:
            model = await provider.get_model_info()
        except Exception as exc:
            return self._failure(
                AgentErrorCode.INFERENCE_FAILED,
                "provider model capability lookup failed",
                details={"error_type": type(exc).__name__},
            )
        if not model.capabilities.structured_json:
            return self._failure(
                AgentErrorCode.UNSUPPORTED_INFERENCE_PLANNING,
                "selected provider/model does not advertise structured JSON capability",
            )

        answers = dict(clarification_answers or {})
        messages = [
            ChatMessage(
                role="system",
                content=(
                    "Return exactly one JSON object and no markdown. Analyze the objective only; "
                    "do not invent tools or execute actions. Schema: "
                    '{"supported":true,"requires_clarification":false,'
                    '"clarification_questions":[],"objective":"string",'
                    '"explicit_plan_supplied":false}'
                ),
            ),
            ChatMessage(
                role="user",
                content=json.dumps(
                    {
                        "objective": task.user_objective,
                        "success_criteria": task.success_criteria,
                        "clarification_answers": answers,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            ),
        ]
        attempts = min(2, budgets.max_model_calls)
        last_error: AgentError | None = None
        for attempt in range(attempts):
            try:
                response = await provider.chat(messages, max_tokens=1_024)
                payload = _parse_json_object(response.content)
                result = IntentAnalysisResult.model_validate(payload)
                if result.objective.strip() == "":
                    raise ValueError("analysis objective is empty")
                if result.requires_clarification and not result.clarification_questions:
                    raise ValueError("clarification requires at least one question")
                return result
            except Exception as exc:
                last_error = AgentError(
                    code=AgentErrorCode.INFERENCE_FAILED,
                    message="provider returned invalid structured intent analysis",
                    details={"attempt": attempt + 1, "error_type": type(exc).__name__},
                )
                if attempt + 1 < attempts:
                    messages.append(
                        ChatMessage(
                            role="user",
                            content=(
                                "Repair the previous response. Return only valid JSON "
                                "matching the schema."
                            ),
                        )
                    )
        return IntentAnalysisResult(
            supported=False,
            objective=task.user_objective,
            error=last_error,
        )

    @staticmethod
    def _failure(
        code: AgentErrorCode,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> IntentAnalysisResult:
        return IntentAnalysisResult(
            supported=False,
            objective="",
            error=AgentError(code=code, message=message, details=details or {}),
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
