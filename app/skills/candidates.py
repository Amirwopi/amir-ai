"""Conservative candidate generation from repeated verified learning evidence."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from app.learning import LearningEvidence, OutcomeLabel
from app.memory import MemoryProvenance

from .models import SkillRevision
from .store import SkillStore

_CANDIDATE_NAMESPACE = uuid.UUID("c5eeff50-6d63-4db4-b3e6-f73c42f2a508")


class SkillCandidateGenerator:
    """Propose draft skills without activation or execution side effects."""

    def __init__(self, skills: SkillStore) -> None:
        self.skills = skills

    def propose(
        self,
        pattern_key: str,
        evidence: Iterable[LearningEvidence],
        *,
        minimum_occurrences: int = 3,
    ) -> SkillRevision | None:
        if not pattern_key.strip():
            raise ValueError("pattern_key must not be blank")
        if minimum_occurrences < 1:
            raise ValueError("minimum_occurrences must be positive")
        matching = [
            item
            for item in evidence
            if item.outcome is OutcomeLabel.SUCCESS
            and item.metadata.get("pattern_key") == pattern_key
            and item.source_event_ids
        ]
        if len(matching) < minimum_occurrences:
            return None
        skill_id = str(uuid.uuid5(_CANDIDATE_NAMESPACE, pattern_key))
        existing = self.skills.inspect(skill_id).current if _exists(self.skills, skill_id) else None
        if existing is not None:
            return existing
        metadata = _candidate_metadata(matching, pattern_key)
        capabilities = _string_values(matching[0].metadata.get("capabilities")) or (
            "verified_pattern",
        )
        permissions = _string_values(matching[0].metadata.get("permissions"))
        implementation_ref = str(
            matching[0].metadata.get("implementation_ref", f"candidate://{pattern_key}")
        )
        return self.skills.create(
            skill_id=skill_id,
            name=str(matching[0].metadata.get("skill_name", f"Candidate: {pattern_key}")),
            description=(
                f"Candidate generated from {len(matching)} repeated successful "
                f"verified executions of pattern {pattern_key}."
            ),
            capabilities=capabilities,
            permissions=permissions,
            implementation_ref=implementation_ref,
            test_refs=tuple(f"learning:{item.evidence_id}" for item in matching),
            provenance=MemoryProvenance(
                source_type="learning_evidence",
                source_id=pattern_key,
                method="repeated_verified_pattern",
                verified=True,
                details={"minimum_occurrences": minimum_occurrences},
            ),
            metadata=metadata,
        )


def _exists(store: SkillStore, skill_id: str) -> bool:
    try:
        store.inspect(skill_id)
    except KeyError:
        return False
    return True


def _string_values(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value else ()
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(str(item) for item in value if str(item))
    return ()


def _candidate_metadata(evidence: list[LearningEvidence], pattern_key: str) -> Mapping[str, Any]:
    return {
        "candidate": True,
        "pattern_key": pattern_key,
        "occurrence_count": len(evidence),
        "evidence_ids": [item.evidence_id for item in evidence],
        "source_event_ids": sorted(
            {event_id for item in evidence for event_id in item.source_event_ids}
        ),
        "outcome": OutcomeLabel.SUCCESS.value,
        "auto_activated": False,
    }
