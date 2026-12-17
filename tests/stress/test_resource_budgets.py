from benchmarks.resource_budgets import (
    BenchmarkBudget,
    measure,
    run_suite,
)


def test_resource_budget_suite_covers_bounded_runtime_paths():
    report = run_suite(records=12)

    assert report.passed
    assert {check.measurement.name for check in report.checks} == {
        "persistence_append",
        "persistence_replay",
        "memory_query",
        "isolated_process_execution",
    }
    assert all(check.measurement.iterations >= 1 for check in report.checks)


def test_resource_budget_reports_elapsed_and_allocation_violations():
    check = measure(
        "deliberate-budget-failure",
        lambda: [0] * 100,
        iterations=1,
        budget=BenchmarkBudget(max_elapsed_seconds=0.0000001, max_peak_bytes=1),
    )

    assert not check.passed
    assert "elapsed_seconds_exceeded" in check.violations
    assert "peak_bytes_exceeded" in check.violations
