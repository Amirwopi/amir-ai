from pathlib import Path

import pytest

from app.memory import MemoryProvenance
from app.skills import SkillStatus, SkillStore


def test_skill_lifecycle_is_versioned_and_restart_safe(tmp_path: Path):
    store = SkillStore(tmp_path / "skills.jsonl")
    provenance = MemoryProvenance(source_type="test", verified=True)
    skill = store.create(
        name="Workspace inspection",
        description="Inspect a bounded workspace",
        capabilities=("inspect",),
        permissions=("filesystem.read",),
        implementation_ref="skill://workspace-inspection@1",
        test_refs=("test:workspace-inspection",),
        provenance=provenance,
        skill_id="inspect",
    )
    testing = store.transition(skill.skill_id, SkillStatus.TESTING, provenance=provenance)
    review = store.transition(skill.skill_id, SkillStatus.REVIEW_REQUIRED, provenance=provenance)
    approved = store.transition(skill.skill_id, SkillStatus.APPROVED, provenance=provenance)
    active = store.transition(skill.skill_id, SkillStatus.ACTIVE, provenance=provenance)
    reopened = SkillStore(store.path).inspect("inspect")

    assert testing.version == 2
    assert review.status is SkillStatus.REVIEW_REQUIRED
    assert approved.status is SkillStatus.APPROVED
    assert active.status is SkillStatus.ACTIVE
    assert reopened.current == active
    assert len(reopened.history) == 5


def test_skill_activation_and_rollback_are_guarded(tmp_path: Path):
    store = SkillStore(tmp_path / "skills.jsonl")
    provenance = MemoryProvenance(source_type="test")
    skill = store.create(
        name="Skill",
        description="Test skill",
        capabilities=("read",),
        implementation_ref="skill://test@1",
        provenance=provenance,
    )

    with pytest.raises(ValueError, match="test references"):
        store.transition(skill.skill_id, SkillStatus.TESTING, provenance=provenance)

    tested = store.revise(
        skill.skill_id,
        test_refs=("test:skill",),
        provenance=provenance,
    )
    store.transition(tested.skill_id, SkillStatus.TESTING, provenance=provenance)
    store.transition(tested.skill_id, SkillStatus.REVIEW_REQUIRED, provenance=provenance)
    store.transition(tested.skill_id, SkillStatus.APPROVED, provenance=provenance)
    active = store.transition(tested.skill_id, SkillStatus.ACTIVE, provenance=provenance)
    rolled_back = store.rollback(active.skill_id, 1, provenance=provenance)

    assert rolled_back.status is SkillStatus.ROLLBACK
    assert rolled_back.implementation_ref == "skill://test@1"
