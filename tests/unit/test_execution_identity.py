from app.execution_identity import (
    BoundaryState,
    classify_boundary,
    idempotency_key,
    operation_id,
)


def test_operation_identity_is_stable_and_attempt_scoped():
    assert operation_id("task", "plan", "step", 1) != operation_id("task", "plan", "step", 2)
    assert idempotency_key("task", "plan", "step", {"b": 2, "a": 1}) == idempotency_key(
        "task", "plan", "step", {"a": 1, "b": 2}
    )


def test_boundary_classification_is_conservative():
    assert (
        classify_boundary(event_recorded=True, checkpoint_recorded=True) is BoundaryState.CONSISTENT
    )
    assert (
        classify_boundary(event_recorded=True, checkpoint_recorded=False)
        is BoundaryState.EVENT_BEFORE_CHECKPOINT
    )
    assert (
        classify_boundary(event_recorded=False, checkpoint_recorded=True)
        is BoundaryState.CHECKPOINT_BEFORE_EVENT
    )
    assert (
        classify_boundary(
            event_recorded=True,
            checkpoint_recorded=False,
            operation_interrupted=True,
            repeatable=False,
        )
        is BoundaryState.REQUIRES_RECONCILIATION
    )
