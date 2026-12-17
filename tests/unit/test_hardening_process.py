from pathlib import Path

from app.hardening import IsolatedProcessRunner, ProcessStatus


def return_value():
    return {"ok": True}


def raise_value():
    raise ValueError("child failure")


def crash_process():
    import os

    os._exit(7)


def slow_process():
    import time

    time.sleep(2)
    return "late"


def test_isolated_runner_returns_only_explicit_success(tmp_path: Path):
    del tmp_path
    outcome = IsolatedProcessRunner().run(return_value, timeout_seconds=2)

    assert outcome.status is ProcessStatus.SUCCEEDED
    assert outcome.result == {"ok": True}
    assert outcome.error_type is None


def test_isolated_runner_classifies_failure_and_crash_without_result():
    failed = IsolatedProcessRunner().run(raise_value, timeout_seconds=2)
    crashed = IsolatedProcessRunner().run(crash_process, timeout_seconds=2)

    assert failed.status is ProcessStatus.FAILED
    assert failed.result is None
    assert failed.error_type == "ValueError"
    assert crashed.status is ProcessStatus.CRASHED
    assert crashed.result is None


def test_isolated_runner_timeout_and_cancellation_are_non_success():
    timed_out = IsolatedProcessRunner().run(slow_process, timeout_seconds=0.05)
    cancelled = IsolatedProcessRunner().run(slow_process, timeout_seconds=2, cancel=lambda: True)

    assert timed_out.status is ProcessStatus.TIMED_OUT
    assert timed_out.result is None
    assert cancelled.status is ProcessStatus.CANCELLED
    assert cancelled.result is None
