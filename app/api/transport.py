"""Dependency-free loopback HTTP transport for the local API service."""

from __future__ import annotations

import asyncio
import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from app.ui import UiRequest, UiTransport
from app.ui.browser import BROWSER_CSS, BROWSER_HTML, BROWSER_JS

from .models import ApiConfig, ApiRequest
from .service import LocalApiService


async def _collect_stream(service: LocalApiService, request: ApiRequest) -> list[Any]:
    chunks = []
    async for chunk in service.stream(request):
        chunks.append(chunk)
    return chunks


class ConnectionGuard:
    """Bounded concurrent-connection admission for the loopback transport."""

    def __init__(self, max_concurrent: int) -> None:
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be positive")
        self.max_concurrent = max_concurrent
        self._semaphore = threading.BoundedSemaphore(max_concurrent)

    def acquire(self) -> bool:
        return self._semaphore.acquire(blocking=False)

    def release(self) -> None:
        self._semaphore.release()

    @property
    def exhausted(self) -> bool:
        return not self.acquire()


class ApiLifecycle:
    """Explicit start/stop wrapper for the local loopback transport."""

    def __init__(
        self,
        service: LocalApiService,
        config: ApiConfig | None = None,
        ui: UiTransport | None = None,
    ) -> None:
        self.service = service
        self.ui = ui
        self.config = config or service.config
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._guard: ConnectionGuard | None = None

    @property
    def address(self) -> tuple[str, int] | None:
        if self._server is None:
            return None
        host, port = self._server.server_address[:2]
        return host, port

    @property
    def running(self) -> bool:
        return self._server is not None and self._thread is not None and self._thread.is_alive()

    def start(self, *, port: int = 0) -> tuple[str, int]:
        if self._server is not None:
            raise RuntimeError("API lifecycle is already started")
        service = self.service
        ui = self.ui
        config = self.config
        guard = ConnectionGuard(config.max_concurrent_connections)
        self._guard = guard

        class Handler(BaseHTTPRequestHandler):
            server_version = "AmirAI/0.1"

            def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
                if not guard.acquire():
                    self._busy()
                    return
                try:
                    if self.path == "/v1/ui":
                        self._ui()
                        return
                    if self.path == "/v1/stream":
                        self._stream()
                        return
                    if self.path != "/v1/dispatch":
                        self._respond(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                        return
                    length = self.headers.get("Content-Length")
                    try:
                        size = int(length or "-1")
                    except ValueError:
                        size = -1
                    if size < 0 or size > 1_000_000:
                        self._respond(
                            HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "request_too_large"}
                        )
                        return
                    try:
                        payload = json.loads(self.rfile.read(size))
                        request = ApiRequest.model_validate(payload)
                    except (json.JSONDecodeError, ValueError, TypeError) as exc:
                        self._respond(
                            HTTPStatus.BAD_REQUEST, {"error": "invalid_json", "message": str(exc)}
                        )
                        return
                    response = service.handle(request)
                    self._respond(response.status_code, response.model_dump(mode="json"))
                finally:
                    guard.release()

            def _ui(self) -> None:
                if ui is None:
                    self._respond(HTTPStatus.NOT_FOUND, {"error": "ui_not_configured"})
                    return
                length = self.headers.get("Content-Length")
                try:
                    size = int(length or "-1")
                except ValueError:
                    size = -1
                if size < 0 or size > 1_000_000:
                    self._respond(
                        HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "request_too_large"}
                    )
                    return
                try:
                    request = UiRequest.model_validate(json.loads(self.rfile.read(size)))
                except (json.JSONDecodeError, ValueError, TypeError) as exc:
                    self._respond(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid_ui_request", "message": str(exc)},
                    )
                    return
                if config.bearer_token is not None and request.bearer_token != config.bearer_token:
                    self._respond(
                        HTTPStatus.UNAUTHORIZED,
                        {"error": "unauthorized", "message": "valid bearer token required"},
                    )
                    return
                try:
                    response = ui.handle(request)
                except (ValueError, TypeError, KeyError) as exc:
                    self._respond(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid_ui_request", "message": str(exc)},
                    )
                    return
                self._respond(HTTPStatus.OK, response.model_dump(mode="json"))

            def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
                if not guard.acquire():
                    self._busy()
                    return
                try:
                    if self.path == "/":
                        self._respond_text(HTTPStatus.OK, "text/html; charset=utf-8", BROWSER_HTML)
                    elif self.path == "/app.css":
                        self._respond_text(HTTPStatus.OK, "text/css; charset=utf-8", BROWSER_CSS)
                    elif self.path == "/app.js":
                        self._respond_text(
                            HTTPStatus.OK, "text/javascript; charset=utf-8", BROWSER_JS
                        )
                    elif self.path == "/healthz":
                        self._respond(HTTPStatus.OK, {"status": "ok", "service": "amir-ai"})
                    elif self.path == "/favicon.ico":
                        self._respond_text(HTTPStatus.NO_CONTENT, "image/x-icon", "")
                    else:
                        self._respond(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                finally:
                    guard.release()

            def _busy(self) -> None:
                self.send_response(HTTPStatus.SERVICE_UNAVAILABLE)
                self.send_header("Content-Type", "application/json")
                self.send_header("Retry-After", "1")
                body = json.dumps({"error": "server_busy"}).encode("utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _stream(self) -> None:
                length = self.headers.get("Content-Length")
                try:
                    size = int(length or "-1")
                except ValueError:
                    size = -1
                if size < 0 or size > 1_000_000:
                    self._respond(
                        HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "request_too_large"}
                    )
                    return
                try:
                    request = ApiRequest.model_validate(json.loads(self.rfile.read(size)))
                    if request.route != "chat.stream":
                        raise ValueError("stream endpoint requires chat.stream route")
                except (json.JSONDecodeError, ValueError, TypeError) as exc:
                    self._respond(
                        HTTPStatus.BAD_REQUEST, {"error": "invalid_json", "message": str(exc)}
                    )
                    return
                try:
                    chunks = asyncio.run(_collect_stream(service, request))
                except Exception as exc:
                    status = getattr(exc, "status_code", HTTPStatus.INTERNAL_SERVER_ERROR)
                    self._respond(int(status), {"error": type(exc).__name__, "message": str(exc)})
                    return
                encoded = b"".join(
                    json.dumps(chunk.model_dump(mode="json"), separators=(",", ":")).encode("utf-8")
                    + b"\n"
                    for chunk in chunks
                )
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _respond_text(self, status: int, content_type: str, body: str) -> None:
                encoded = body.encode("utf-8")
                self.send_response(int(status))
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def _respond(self, status: int, body: dict[str, Any]) -> None:
                encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode(
                    "utf-8"
                )
                self.send_response(int(status))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        self._server = ThreadingHTTPServer((config.host, port), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, name="amir-api", daemon=True
        )
        self._thread.start()
        return self.address or (config.host, port)

    def stop(self) -> None:
        if self._server is None:
            return
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        self._guard = None
        server.shutdown()
        server.server_close()
        if thread is not None:
            thread.join(timeout=5.0)

    def __enter__(self) -> ApiLifecycle:
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.stop()
