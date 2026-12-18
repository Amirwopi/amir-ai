"""Phase 13 acceptance: multi-host validation, live profiling, proxy review."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.release.host_matrix import HostCheckRunner, HostCheckStatus
from app.release.proxy_review import (
    ProxyDeploymentProfile,
    ProxyFindingSeverity,
    review_proxy_deployment,
)


def test_host_matrix_reports_each_host_honestly():
    runner = HostCheckRunner(
        {
            "host-a": lambda: {"ok": True},
            "host-b": lambda: (_ for _ in ()).throw(AssertionError("check failed")),
            "host-c": lambda: (_ for _ in ()).throw(ConnectionError("no route")),
        }
    )

    report = runner.run("install_metadata", lambda outcome: None)

    assert report.check_name == "install_metadata"
    assert report.host_count == 3
    statuses = {item.host_id: item.status for item in report.results}
    assert statuses["host-a"] is HostCheckStatus.PASSED
    assert statuses["host-b"] is HostCheckStatus.FAILED
    assert statuses["host-c"] is HostCheckStatus.UNAVAILABLE
    assert report.failed == 1
    assert report.unavailable == 1
    assert report.complete is False


def test_host_matrix_check_assertions_fail_the_host():
    runner = HostCheckRunner({"host-a": lambda: {"files": 1}, "host-b": lambda: {"files": 2}})

    report = runner.run(
        "artifact_presence",
        lambda outcome: (_ for _ in ()).throw(AssertionError("missing"))
        if not outcome["files"]
        else None,
    )

    assert report.passed == 2
    assert report.complete is True


def test_host_matrix_requires_hosts_and_check_name():
    with pytest.raises(ValueError):
        HostCheckRunner({})
    runner = HostCheckRunner({"host-a": lambda: True})
    with pytest.raises(ValueError):
        runner.run("  ", lambda outcome: None)


class _LlamaServerHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        if self.path.endswith("/models"):
            body = b'{"data": [{"id": "demo-model"}]}'
        else:
            body = b'{"status": "ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = b'{"choices": [{"message": {"role": "assistant", "content": "ready"}}]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        return


@pytest.mark.anyio
async def test_live_profiler_measures_a_reachable_server():
    from benchmarks.live_inference_profile import LiveInferenceProfiler

    server = ThreadingHTTPServer(("127.0.0.1", 0), _LlamaServerHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        profiler = LiveInferenceProfiler(f"http://{host}:{port}/v1", model="demo-model")
        report = await profiler.run(iterations=2)
        assert report.available is True
        assert report.profile is not None
        assert report.profile.iterations == 2
        assert report.profile.elapsed_seconds >= 0.0
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.anyio
async def test_live_profiler_reports_unavailable_servers_honestly():
    from benchmarks.live_inference_profile import LiveInferenceProfiler

    profiler = LiveInferenceProfiler("http://127.0.0.1:9", model="demo-model", timeout_seconds=1.0)

    report = await profiler.run(iterations=3)

    assert report.available is False
    assert "unreachable" in report.reason
    assert report.profile is not None
    assert report.profile.gpu_memory_bytes.available is False
    assert report.profile.requests_per_second == 0.0


def _profile(**overrides) -> ProxyDeploymentProfile:
    defaults = {
        "upstream_host": "127.0.0.1",
        "upstream_port": 8080,
        "tls_terminated": True,
        "bearer_forwarded": True,
        "public_exposure": False,
        "multi_user_profile": False,
        "request_body_limit_bytes": 1_000_000,
    }
    defaults.update(overrides)
    return ProxyDeploymentProfile(**defaults)


def test_proxy_review_approves_the_documented_runbook_profile():
    review = review_proxy_deployment(_profile())

    assert review.approved is True
    assert review.blocking == ()
    assert any(item.code == "profile_matches_documented_runbook" for item in review.findings)


def test_proxy_review_blocks_unsafe_profiles():
    unsafe = review_proxy_deployment(
        _profile(
            upstream_host="0.0.0.0",
            tls_terminated=False,
            bearer_forwarded=False,
            public_exposure=True,
            request_body_limit_bytes=5_000_000,
        )
    )

    assert unsafe.approved is False
    codes = {item.code for item in unsafe.blocking}
    assert {
        "upstream_not_loopback",
        "tls_not_terminated",
        "bearer_not_required",
        "public_exposure_without_multi_user_profile",
    } <= codes
    warnings = {
        item.code for item in unsafe.findings if item.severity is ProxyFindingSeverity.WARNING
    }
    assert "body_limit_above_api_limit" in warnings


def test_proxy_review_flags_reviewed_public_exposure_for_re_review():
    review = review_proxy_deployment(_profile(public_exposure=True, multi_user_profile=True))

    assert review.approved is True
    assert any(item.code == "public_exposure_reviewed" for item in review.findings)
    assert all(item.severity is not ProxyFindingSeverity.BLOCKING for item in review.findings)
