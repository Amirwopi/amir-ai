import io
import json
import logging

from app.observability import configure_logging, log_context, redact_sensitive


def test_redaction_handles_keys_and_credential_like_strings():
    value = {
        "api_key": "secret-value",
        "nested": {"token": "abc"},
        "message": "Authorization: Bearer abc123 password=hidden",
    }

    redacted = redact_sensitive(value)

    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["nested"]["token"] == "[REDACTED]"
    assert "abc123" not in redacted["message"]
    assert "hidden" not in redacted["message"]


def test_structured_logging_includes_context_and_does_not_leak_secret():
    stream = io.StringIO()
    logger = configure_logging(level=logging.INFO, stream=stream)
    child = logging.getLogger("amir_ai.test")
    with log_context(task_id="task-1", correlation_id="corr-1"):
        child.info(
            "request completed token=secret",
            extra={"event_name": "request.completed", "structured": {"api_key": "hidden"}},
        )

    record = json.loads(stream.getvalue().splitlines()[-1])
    assert record["event"] == "request.completed"
    assert record["task_id"] == "task-1"
    assert record["correlation_id"] == "corr-1"
    assert "secret" not in stream.getvalue()
    assert "hidden" not in stream.getvalue()
    logger.handlers.clear()


def test_exception_trace_is_redacted():
    stream = io.StringIO()
    logger = configure_logging(level=logging.INFO, stream=stream)
    child = logging.getLogger("amir_ai.exception")
    try:
        raise RuntimeError("token=trace-secret")
    except RuntimeError:
        child.exception("operation failed")

    assert "trace-secret" not in stream.getvalue()
    assert "[REDACTED]" in stream.getvalue()
    logger.handlers.clear()


def test_rotating_file_handler_retains_bounded_backups(tmp_path):
    log_path = tmp_path / "amir.log"
    logger = configure_logging(
        level=logging.INFO,
        log_file=log_path,
        max_bytes=200,
        retention_count=2,
        stream=io.StringIO(),
    )
    child = logging.getLogger("amir_ai.rotation")
    for index in range(30):
        child.info("record-%s", index)
    for handler in logger.handlers:
        handler.flush()
        handler.close()
    logger.handlers.clear()

    files = list(tmp_path.glob("amir.log*"))
    assert 1 <= len(files) <= 3
    assert all(file.stat().st_size <= 400 for file in files)
