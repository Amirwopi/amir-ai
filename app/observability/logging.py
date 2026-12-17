"""Structured operational logging with conservative secret redaction."""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import logging.handlers
import re
import sys
import traceback
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

_LOG_CONTEXT: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar(
    "amir_log_context", default=None
)
_SENSITIVE_KEY = re.compile(
    r"(?:api[_-]?key|authorization|cookie|password|passwd|secret|token|private[_-]?key)",
    re.IGNORECASE,
)
_SENSITIVE_VALUE = re.compile(
    r"(?i)(bearer\s+|(?:api[_-]?key|token|password|secret)\s*[:=]\s*)([^\s,;]+)"
)
_REDACTED = "[REDACTED]"


class ContextFilter(logging.Filter):
    """Adds stable structured context fields to every operational record."""

    def filter(self, record: logging.LogRecord) -> bool:
        context = _LOG_CONTEXT.get() or {}
        record.component = getattr(record, "component", record.name)
        record.event_name = getattr(record, "event_name", "log")
        record.task_id = getattr(record, "task_id", context.get("task_id", ""))
        record.correlation_id = getattr(record, "correlation_id", context.get("correlation_id", ""))
        record.message_redacted = redact_sensitive(record.getMessage())
        return True


class StructuredFormatter(logging.Formatter):
    """Serializes operational records as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "severity": record.levelname,
            "component": getattr(record, "component", record.name),
            "event": getattr(record, "event_name", "log"),
            "message": getattr(record, "message_redacted", redact_sensitive(record.getMessage())),
            "task_id": getattr(record, "task_id", ""),
            "correlation_id": getattr(record, "correlation_id", ""),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive(
                "".join(traceback.format_exception(*record.exc_info)).strip()
            )
        extra = getattr(record, "structured", None)
        if isinstance(extra, Mapping):
            payload["data"] = redact_sensitive(dict(extra))
        return json.dumps(payload, ensure_ascii=False, default=str, separators=(",", ":"))


def redact_sensitive(value: Any) -> Any:
    """Recursively redact common credential fields and credential-like strings."""

    if isinstance(value, Mapping):
        return {
            str(key): _REDACTED if _SENSITIVE_KEY.search(str(key)) else redact_sensitive(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_sensitive(item) for item in value)
    if isinstance(value, str):
        return _SENSITIVE_VALUE.sub(r"\1" + _REDACTED, value)
    return value


@contextlib.contextmanager
def log_context(**values: str | None) -> Iterator[None]:
    """Temporarily attach task/correlation identifiers to current-context logs."""

    current = dict(_LOG_CONTEXT.get() or {})
    current.update({key: value for key, value in values.items() if value is not None})
    token = _LOG_CONTEXT.set(current)
    try:
        yield
    finally:
        _LOG_CONTEXT.reset(token)


def get_logger(component: str) -> logging.Logger:
    """Return a logger using the application's component namespace."""

    return logging.getLogger(f"amir_ai.{component}")


def configure_logging(
    *,
    level: int = logging.INFO,
    log_file: Path | None = None,
    retention_count: int = 5,
    max_bytes: int = 5_000_000,
    stream: Any = None,
) -> logging.Logger:
    """Configure idempotent structured console/file operational logging."""

    root = logging.getLogger("amir_ai")
    root.setLevel(level)
    root.propagate = False
    formatter = StructuredFormatter()
    context_filter = ContextFilter()

    if not root.handlers:
        console = logging.StreamHandler(stream or sys.stderr)
        console.setFormatter(formatter)
        console.addFilter(context_filter)
        root.addHandler(console)
    if log_file is not None and not any(
        isinstance(handler, logging.handlers.RotatingFileHandler)
        and Path(handler.baseFilename) == log_file.resolve()
        for handler in root.handlers
    ):
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=max_bytes,
            backupCount=retention_count,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(context_filter)
        root.addHandler(file_handler)
    return root


def log_event(
    logger: logging.Logger,
    level: int,
    event_name: str,
    message: str,
    *,
    task_id: str | None = None,
    correlation_id: str | None = None,
    data: Mapping[str, Any] | None = None,
) -> None:
    """Emit one structured operational log record without persisting an event."""

    logger.log(
        level,
        message,
        extra={
            "event_name": event_name,
            "task_id": task_id or "",
            "correlation_id": correlation_id or "",
            "structured": redact_sensitive(dict(data or {})),
        },
    )
