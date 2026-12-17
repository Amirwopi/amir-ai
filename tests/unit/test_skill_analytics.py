from pathlib import Path

from app.skills import (
    SkillAnalytics,
    SkillLifecycleEvent,
    SkillUsageEvent,
    SkillUsageOutcome,
)


def test_skill_usage_analytics_rebuilds_after_restart(tmp_path: Path):
    analytics = SkillAnalytics(tmp_path / "usage.jsonl")
    analytics.record_lifecycle(SkillLifecycleEvent(skill_id="inspect", version=1, status="active"))
    analytics.record_usage(
        SkillUsageEvent(
            skill_id="inspect",
            version=1,
            outcome=SkillUsageOutcome.SUCCESS,
            duration_seconds=1.0,
            source_task_id="task-1",
        )
    )
    analytics.record_usage(
        SkillUsageEvent(
            skill_id="inspect",
            version=1,
            outcome=SkillUsageOutcome.FAILURE,
            duration_seconds=3.0,
            source_task_id="task-2",
        )
    )

    reopened = SkillAnalytics(tmp_path / "usage.jsonl")
    summary = reopened.summary_for("inspect", 1)

    assert summary is not None
    assert summary.invocation_count == 2
    assert summary.success_count == 1
    assert summary.failure_count == 1
    assert summary.success_rate == 0.5
    assert summary.average_duration_seconds == 2.0
    assert summary.lifecycle_status == "active"


def test_empty_skill_usage_has_no_summary(tmp_path: Path):
    analytics = SkillAnalytics(tmp_path / "usage.jsonl")

    assert analytics.summaries() == []
    assert analytics.summary_for("missing", 1) is None
