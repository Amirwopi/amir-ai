from app.autonomy import (
    ActionClass,
    AutonomyEvaluator,
    AutonomyLevel,
    AutonomyPolicy,
    AutonomyRequest,
    GlobalPause,
)


def request(action: ActionClass, *, approved: bool = False) -> AutonomyRequest:
    return AutonomyRequest(task_id="task-1", action=action, approval_granted=approved)


def test_autonomy_fails_closed_at_observe_and_prohibited_actions():
    evaluator = AutonomyEvaluator()

    observe = evaluator.evaluate(request(ActionClass.READ_ONLY))
    prohibited = evaluator.evaluate(request(ActionClass.DESTRUCTIVE))

    assert not observe.allowed
    assert not prohibited.allowed
    assert prohibited.escalated


def test_bounded_execute_requires_approval_for_writes_and_allows_read_only():
    evaluator = AutonomyEvaluator(AutonomyPolicy(level=AutonomyLevel.BOUNDED_EXECUTE))

    read_only = evaluator.evaluate(request(ActionClass.READ_ONLY))
    write = evaluator.evaluate(request(ActionClass.WRITE))
    approved = evaluator.evaluate(request(ActionClass.WRITE, approved=True))

    assert read_only.allowed
    assert not write.allowed
    assert write.requires_approval
    assert approved.allowed


def test_global_pause_denies_and_resume_restores_policy_evaluation():
    pause = GlobalPause()
    evaluator = AutonomyEvaluator(AutonomyPolicy(level=AutonomyLevel.BOUNDED_EXECUTE), pause=pause)
    pause.pause()
    paused = evaluator.evaluate(request(ActionClass.READ_ONLY))
    pause.resume()
    resumed = evaluator.evaluate(request(ActionClass.READ_ONLY))

    assert not paused.allowed
    assert paused.escalated
    assert resumed.allowed
