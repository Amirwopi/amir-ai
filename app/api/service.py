"""Dependency-free local API application service."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Callable
from typing import Any

from app.autonomy import DurableAutonomyQueue, InterventionStore
from app.autonomy.queue import QueueJobStatus
from app.config import Settings
from app.memory import MemoryKind, MemoryQuery, MemoryStore
from app.persistence import EventStore
from app.recovery import RecoveryController
from app.research import ResearchObjective, ResearchStore
from app.tasks import CheckpointStore, TaskRepository
from app.tools import ToolRegistry
from app.ui.projection import permission_view, research_card, system_view

from .models import (
    ApiConfig,
    ApiRequest,
    ApiResponse,
    ChatStreamRequest,
    InterventionResolveRequest,
    MemoryQueryRequest,
    QueueJobRequest,
    ResearchDetailRequest,
    ResearchListRequest,
    ResearchObjectiveRequest,
    TaskCreateRequest,
    TaskGetRequest,
    TaskListRequest,
    ToolLookupRequest,
    ToolValidateRequest,
)
from .streaming import bounded_stream


class ApiError(RuntimeError):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class RequestRateLimiter:
    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, client_id: str) -> bool:
        now = time.monotonic()
        with self._lock:
            requests = self._requests[client_id]
            while requests and now - requests[0] >= self.window_seconds:
                requests.popleft()
            if len(requests) >= self.limit:
                return False
            requests.append(now)
            return True


class LocalApiService:
    """Typed local API boundary over application-owned repositories."""

    def __init__(
        self,
        *,
        events: EventStore,
        tasks: TaskRepository,
        memory: MemoryStore,
        research: ResearchStore,
        config: ApiConfig | None = None,
        settings: Settings | None = None,
        diagnostics_provider: Callable[[], dict[str, Any]] | None = None,
        models_provider: Callable[[], list[dict[str, Any]]] | None = None,
        stream_provider: Any | None = None,
        tools: ToolRegistry | None = None,
        autonomy_queue: DurableAutonomyQueue | None = None,
        checkpoints: CheckpointStore | None = None,
        interventions: InterventionStore | None = None,
        pause_provider: Callable[[], bool] | None = None,
    ) -> None:
        self.events = events
        self.tasks = tasks
        self.memory = memory
        self.research = research
        self.config = config or ApiConfig()
        self.settings = settings or Settings()
        self.diagnostics_provider = diagnostics_provider
        self.models_provider = models_provider
        self.stream_provider = stream_provider
        self.tools = tools
        self.autonomy_queue = autonomy_queue
        self.checkpoints = checkpoints
        self.interventions = interventions
        self.pause_provider = pause_provider
        self.limiter = RequestRateLimiter(
            self.config.requests_per_window,
            self.config.window_seconds,
        )

    def handle(self, request: ApiRequest) -> ApiResponse:
        try:
            self._authorize(request)
            if not self.limiter.allow(request.client_id):
                raise ApiError(429, "rate_limited", "request rate limit exceeded")
            body = self._dispatch(request)
            status_code = 200
        except ApiError as exc:
            body = {"error": exc.code, "message": exc.message}
            status_code = exc.status_code
        except (KeyError, ValueError) as exc:
            body = {"error": "invalid_request", "message": str(exc)}
            status_code = 400
        except Exception:
            body = {"error": "internal_error", "message": "internal API error"}
            status_code = 500
        self.events.append_event(
            event_type="api.request",
            provenance="local_api",
            payload={
                "request_id": request.request_id,
                "route": request.route,
                "client_id": request.client_id,
                "status_code": status_code,
            },
        )
        return ApiResponse(request_id=request.request_id, status_code=status_code, body=body)

    def _authorize(self, request: ApiRequest) -> None:
        if (
            self.config.bearer_token is not None
            and request.bearer_token != self.config.bearer_token
        ):
            raise ApiError(401, "unauthorized", "valid bearer token required")

    def _dispatch(self, request: ApiRequest) -> Any:
        handlers: dict[str, Callable[[dict[str, Any]], Any]] = {
            "health": self._health,
            "tasks.create": self._create_task,
            "tasks.get": self._get_task,
            "tasks.list": self._list_tasks,
            "tasks.history": self._task_history,
            "memory.query": self._query_memory,
            "memory.inspect": self._inspect_memory,
            "research.objective.create": self._create_research_objective,
            "research.objectives.list": self._list_research_objectives,
            "research.objective.detail": self._research_objective_detail,
            "diagnostics": self._diagnostics,
            "models": self._models,
            "configuration": self._configuration,
            "tools.list": self._list_tools,
            "tools.describe": self._describe_tool,
            "tools.validate": self._validate_tool,
            "autonomy.reconcile": self._reconcile_autonomy,
            "autonomy.requeue": self._requeue_autonomy,
            "autonomy.interventions.list": self._list_interventions,
            "autonomy.interventions.decide": self._decide_intervention,
            "system.restart_recovery": self._restart_recovery,
            "system.status": self._system_status,
        }
        return handlers[request.route](request.payload)

    @staticmethod
    def _health(payload: dict[str, Any]) -> dict[str, str]:
        if payload:
            raise ValueError("health does not accept a payload")
        return {"status": "ok", "service": "amir-ai"}

    def _create_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = TaskCreateRequest.model_validate(payload)
        task = self.tasks.create(
            request.objective,
            success_criteria=request.success_criteria,
            task_id=request.task_id,
            session_id=request.session_id,
        )
        return task.model_dump(mode="json")

    def _get_task(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = TaskGetRequest.model_validate(payload)
        return self.tasks.get(request.task_id).model_dump(mode="json")

    def _list_tasks(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        request = TaskListRequest.model_validate(payload)
        return [task.model_dump(mode="json") for task in self.tasks.list(limit=request.limit)]

    def _task_history(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        request = TaskGetRequest.model_validate(payload)
        return [event.model_dump(mode="json") for event in self.events.for_task(request.task_id)]

    def _query_memory(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        request = MemoryQueryRequest.model_validate(payload)
        query = MemoryQuery(
            exact_content=request.exact_content,
            metadata=request.metadata,
            kind=MemoryKind(request.kind) if request.kind else None,
            user_id=request.user_id,
            session_id=request.session_id,
            limit=request.limit,
        )
        return [hit.model_dump(mode="json") for hit in self.memory.query(query)]

    def _inspect_memory(self, payload: dict[str, Any]) -> dict[str, Any]:
        memory_id = str(payload.get("memory_id", ""))
        if not memory_id:
            raise ValueError("memory_id is required")
        return self.memory.inspect(memory_id).model_dump(mode="json")

    def _create_research_objective(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = ResearchObjectiveRequest.model_validate(payload)
        objective = self.research.add_objective(ResearchObjective(**request.model_dump()))
        return objective.model_dump(mode="json")

    def _list_research_objectives(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        request = ResearchListRequest.model_validate(payload)
        return [
            research_card(self.research, objective.objective_id).model_dump(mode="json")
            for objective in self.research.objectives(limit=request.limit)
        ]

    def _research_objective_detail(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = ResearchDetailRequest.model_validate(payload)
        objective = self.research.objective(request.objective_id)
        sources = self.research.sources(request.objective_id)[: request.source_limit]
        evidence = self.research.evidence(request.objective_id)[: request.evidence_limit]
        citations = self.research.citations(request.objective_id)[: request.citation_limit]
        runs = self.research.runs(request.objective_id)[: request.run_limit]
        return {
            "objective": objective.model_dump(mode="json"),
            "sources": [item.model_dump(mode="json") for item in sources],
            "evidence": [item.model_dump(mode="json") for item in evidence],
            "citations": [item.model_dump(mode="json") for item in citations],
            "runs": [item.model_dump(mode="json") for item in runs],
        }

    def _diagnostics(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload:
            raise ValueError("diagnostics does not accept a payload")
        if self.diagnostics_provider is None:
            return {"status": "not_configured", "provider": None}
        return self.diagnostics_provider()

    def _models(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        if payload:
            raise ValueError("models does not accept a payload")
        if self.models_provider is None:
            return []
        return self.models_provider()

    def _reconcile_autonomy(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        if payload:
            raise ValueError("autonomy.reconcile does not accept a payload")
        if self.autonomy_queue is None:
            raise ApiError(503, "autonomy_unavailable", "autonomy queue is not configured")
        recoveries = self.autonomy_queue.reconcile_after_restart()
        return [item.model_dump(mode="json") for item in recoveries]

    def _requeue_autonomy(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.autonomy_queue is None:
            raise ApiError(503, "autonomy_unavailable", "autonomy queue is not configured")
        request = QueueJobRequest.model_validate(payload)
        job = self.autonomy_queue.requeue_reconciled(request.job_id)
        return job.model_dump(mode="json")

    def _restart_recovery(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Reconcile task/checkpoint state after a process restart, then audit it.

        Runs the recovery controller in non-dry-run mode so the canonical
        ``task.recovery_attempted`` events are recorded, records one
        ``api.restart_recovery`` audit event, and returns the typed report.
        Decisions stay conservative: auto-recoverable tasks are reported for
        the caller (typically the autonomy queue) to requeue explicitly, while
        uncertain tasks remain flagged for human reconciliation.
        """

        if payload:
            raise ValueError("system.restart_recovery does not accept a payload")
        if self.checkpoints is None:
            raise ApiError(503, "recovery_unavailable", "checkpoint store is not configured")
        report = RecoveryController(self.events, self.checkpoints).reconcile(dry_run=False)
        summary = {
            "task_count": report.task_count,
            "requires_human_reconciliation": len(report.requires_human_reconciliation()),
            "auto_recoverable": len(report.auto_recoverable()),
            "recorded_event_ids": report.recorded_event_ids,
            "tasks": [task.model_dump(mode="json") for task in report.tasks],
        }
        self.events.append_event(
            event_type="api.restart_recovery",
            provenance="local_api",
            payload={
                "task_count": summary["task_count"],
                "requires_human_reconciliation": summary["requires_human_reconciliation"],
                "auto_recoverable": summary["auto_recoverable"],
            },
        )
        return summary

    def _list_interventions(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        if self.interventions is None:
            raise ApiError(503, "interventions_unavailable", "intervention store is not configured")
        records = self.interventions.records()
        return [record.model_dump(mode="json") for record in records]

    def _decide_intervention(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.interventions is None:
            raise ApiError(503, "interventions_unavailable", "intervention store is not configured")
        request = InterventionResolveRequest.model_validate(payload)
        record = (
            self.interventions.resolve(
                request.intervention_id, operator=request.operator, note=request.note
            )
            if request.resolve
            else self.interventions.acknowledge(
                request.intervention_id, operator=request.operator, note=request.note
            )
        )
        self.events.append_event(
            event_type="autonomy.intervention_decided",
            provenance="local_api",
            payload={
                "intervention_id": record.intervention_id,
                "job_id": record.job_id,
                "status": record.status.value,
                "operator": record.operator,
            },
        )
        return record.model_dump(mode="json")

    def _list_tools(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        if payload:
            raise ValueError("tools.list does not accept a payload")
        if self.tools is None:
            return []
        return [item.model_dump(mode="json") for item in self.tools.list_tools()]

    def _describe_tool(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.tools is None:
            raise ApiError(503, "tools_unavailable", "tool registry is not configured")
        request = ToolLookupRequest.model_validate(payload)
        return self.tools.describe(request.name, request.version).model_dump(mode="json")

    def _validate_tool(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.tools is None:
            raise ApiError(503, "tools_unavailable", "tool registry is not configured")
        request = ToolValidateRequest.model_validate(payload)
        return self.tools.validate_arguments(
            request.name,
            request.arguments,
            request.version,
        ).model_dump(mode="json")

    async def stream(self, request: ApiRequest) -> AsyncIterator[Any]:
        """Stream a validated request through the injected provider."""
        self._authorize(request)
        if not self.limiter.allow(request.client_id):
            raise ApiError(429, "rate_limited", "request rate limit exceeded")
        if self.stream_provider is None:
            raise ApiError(503, "streaming_unavailable", "stream provider is not configured")
        stream_request = ChatStreamRequest.model_validate(request.payload)
        self.events.append_event(
            event_type="api.stream.started",
            provenance="local_api",
            payload={"request_id": request.request_id, "client_id": request.client_id},
        )
        try:
            async for chunk in bounded_stream(
                self.stream_provider,
                stream_request.messages,
                request_id=request.request_id,
                max_chunks=stream_request.max_chunks,
                max_bytes=stream_request.max_bytes,
            ):
                yield chunk
        except Exception as exc:
            self.events.append_event(
                event_type="api.stream.failed",
                provenance="local_api",
                payload={
                    "request_id": request.request_id,
                    "client_id": request.client_id,
                    "error": type(exc).__name__,
                },
            )
            raise
        else:
            self.events.append_event(
                event_type="api.stream.completed",
                provenance="local_api",
                payload={"request_id": request.request_id, "client_id": request.client_id},
            )

    def _configuration(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload:
            raise ValueError("configuration does not accept a payload")
        return {
            "base_url": self.settings.base_url,
            "model": self.settings.model,
            "context_size": self.settings.context_size,
            "timeout": self.settings.timeout,
            "connect_timeout": self.settings.connect_timeout,
            "max_retries": self.settings.max_retries,
            "temperature": self.settings.temperature,
            "top_p": self.settings.top_p,
            "max_tokens": self.settings.max_tokens,
            "reasoning_effort": self.settings.reasoning_effort,
            "n_threads": self.settings.n_threads,
            "n_gpu_layers": self.settings.n_gpu_layers,
            "api_key_configured": self.settings.api_key is not None,
        }

    def _system_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Compose the actual-state dashboard payload from canonical stores.

        Every subsystem that is not configured is reported as explicitly
        unavailable instead of being silently omitted or fabricated.
        """

        if payload:
            raise ValueError("system.status does not accept a payload")
        memory_records = len(self.memory.current(include_expired=True))
        system = system_view(self.events.stats(), memory_records, self.checkpoints, self.config)
        paused = self.pause_provider() if self.pause_provider is not None else None
        queue_summary = None
        if self.autonomy_queue is not None:
            counts: dict[str, int] = {}
            for job in self.autonomy_queue.current().values():
                counts[job.status.value] = counts.get(job.status.value, 0) + 1
            queue_summary = {
                "total": sum(counts.values()),
                "status_counts": counts,
                "active_statuses": [
                    status.value
                    for status in (
                        QueueJobStatus.QUEUED,
                        QueueJobStatus.RUNNING,
                        QueueJobStatus.REQUIRES_RECONCILIATION,
                    )
                ],
            }
        interventions_summary = None
        if self.interventions is not None:
            records = self.interventions.records()
            interventions_summary = {
                "total": len(records),
                "open": sum(1 for record in records if record.status.value == "open"),
            }
        return {
            "system": system.model_dump(mode="json"),
            "permissions": permission_view(self.tools, self.config).model_dump(mode="json"),
            "availability": {
                "diagnostics": self.diagnostics_provider is not None,
                "models": self.models_provider is not None,
                "stream": self.stream_provider is not None,
                "tools": self.tools is not None,
                "autonomy_queue": self.autonomy_queue is not None,
                "interventions": self.interventions is not None,
                "checkpoints": self.checkpoints is not None,
                "pause": self.pause_provider is not None,
            },
            "pause": {"available": self.pause_provider is not None, "paused": paused},
            "models": self._models({}),
            "autonomy": {"queue": queue_summary, "interventions": interventions_summary},
        }
