from pathlib import Path

from app.learning import LearningEvidence, OutcomeLabel
from app.skills import SkillCandidateGenerator, SkillStatus, SkillStore


def make_evidence(index: int, *, success: bool = True) -> LearningEvidence:
    return LearningEvidence(
        task_id=f"task-{index}",
        objective="inspect workspace",
        outcome=OutcomeLabel.SUCCESS if success else OutcomeLabel.FAILURE,
        duration_seconds=1.0,
        steps_planned=1,
        steps_completed=1 if success else 0,
        tool_calls=1,
        verification_calls=1,
        recovery_count=0,
        source_event_ids=(f"event-{index}",),
        metadata={
            "pattern_key": "workspace-inspection",
            "skill_name": "Workspace inspection",
            "capabilities": ["inspect"],
            "permissions": ["filesystem.read"],
            "implementation_ref": "candidate://workspace-inspection",
        },
    )


def test_candidate_generation_requires_repeated_verified_successes(tmp_path: Path):
    store = SkillStore(tmp_path / "skills.jsonl")
    generator = SkillCandidateGenerator(store)

    assert generator.propose("workspace-inspection", [make_evidence(1)]) is None

    candidate = generator.propose(
        "workspace-inspection",
        [make_evidence(1), make_evidence(2), make_evidence(3)],
    )

    assert candidate is not None
    assert candidate.status is SkillStatus.DRAFT
    assert candidate.metadata["auto_activated"] is False
    assert candidate.metadata["occurrence_count"] == 3
    assert len(candidate.test_refs) == 3


def test_candidate_generation_is_idempotent_and_excludes_failures(tmp_path: Path):
    store = SkillStore(tmp_path / "skills.jsonl")
    generator = SkillCandidateGenerator(store)
    evidence = [
        make_evidence(1),
        make_evidence(2),
        make_evidence(3),
        make_evidence(4, success=False),
    ]

    first = generator.propose("workspace-inspection", evidence)
    second = generator.propose("workspace-inspection", evidence)

    assert first is not None
    assert second is not None
    assert first.revision_id == second.revision_id
    assert len(store.events()) == 1
