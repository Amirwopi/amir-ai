"""Dependency-free local API application service."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any

from app.memory import MemoryKind, MemoryQuery, MemoryStore
from app.persistence import EventStore
from app.research import ResearchObjective, ResearchStore
from app.tasks import TaskRepository

from .models import (
    ApiConfig,
    ApiRequest,
    ApiResponse,
    MemoryQueryRequest,
    ResearchObjectiveRequest,
    TaskCreateRequest,
    TaskGetRequest,
)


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
    ) -> None:
        self.events = events
        self.tasks = tasks
        self.memory = memory
        self.research = research
        self.config = config or ApiConfig()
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
            "tasks.history": self._task_history,
            "memory.query": self._query_memory,
            "memory.inspect": self._inspect_memory,
            "research.objective.create": self._create_research_objective,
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
