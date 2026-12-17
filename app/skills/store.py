"""Append-only skill lifecycle store with explicit promotion gates."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.persistence import JsonlRecordStore

from .models import SkillInspection, SkillRevision, SkillStatus


class SkillStore:
    """Versioned skill registry; no transition mutates an existing revision."""

    def __init__(self, path: Path) -> None:
        self._records = JsonlRecordStore(path, SkillRevision)

    @property
    def path(self) -> Path:
        return self._records.path

    def events(self) -> list[SkillRevision]:
        return self._records.list_records()

    def inspect(self, skill_id: str) -> SkillInspection:
        history = tuple(item for item in self.events() if item.skill_id == skill_id)
        if not history:
            raise KeyError(f"unknown skill ID: {skill_id}")
        return SkillInspection(
            skill_id=skill_id,
            current=_current(history),
            history=history,
        )

    def create(
        self,
        *,
        name: str,
        description: str,
        capabilities: Iterable[str],
        implementation_ref: str,
        provenance: Any,
        permissions: Iterable[str] = (),
        dependencies: Iterable[str] = (),
        test_refs: Iterable[str] = (),
        metadata: Mapping[str, Any] | None = None,
        skill_id: str | None = None,
    ) -> SkillRevision:
        revision = SkillRevision(
            skill_id=skill_id or str(uuid.uuid4()),
            version=1,
            name=name,
            description=description,
            capabilities=tuple(capabilities),
            permissions=tuple(permissions),
            dependencies=tuple(dependencies),
            implementation_ref=implementation_ref,
            test_refs=tuple(test_refs),
            provenance=provenance,
            metadata=dict(metadata or {}),
        )
        return self._records.append(revision)

    def revise(
        self,
        skill_id: str,
        *,
        provenance: Any,
        name: str | None = None,
        description: str | None = None,
        capabilities: Iterable[str] | None = None,
        permissions: Iterable[str] | None = None,
        dependencies: Iterable[str] | None = None,
        implementation_ref: str | None = None,
        test_refs: Iterable[str] | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> SkillRevision:
        current = self.inspect(skill_id).current
        if current is None:
            raise KeyError(f"unknown skill ID: {skill_id}")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "name": name if name is not None else current.name,
                    "description": description if description is not None else current.description,
                    "capabilities": tuple(capabilities)
                    if capabilities is not None
                    else current.capabilities,
                    "permissions": tuple(permissions)
                    if permissions is not None
                    else current.permissions,
                    "dependencies": tuple(dependencies)
                    if dependencies is not None
                    else current.dependencies,
                    "implementation_ref": implementation_ref
                    if implementation_ref is not None
                    else current.implementation_ref,
                    "test_refs": tuple(test_refs) if test_refs is not None else current.test_refs,
                    "metadata": dict(metadata) if metadata is not None else current.metadata,
                    "status": SkillStatus.DRAFT,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    def transition(self, skill_id: str, target: SkillStatus, *, provenance: Any) -> SkillRevision:
        current = self.inspect(skill_id).current
        if current is None:
            raise KeyError(f"unknown skill ID: {skill_id}")
        self._validate_transition(current, target)
        if target is SkillStatus.TESTING and not current.test_refs:
            raise ValueError("testing requires test references")
        if target is SkillStatus.APPROVED and current.status is not SkillStatus.REVIEW_REQUIRED:
            raise ValueError("approval requires review_required status")
        if target is SkillStatus.ACTIVE and current.status is not SkillStatus.APPROVED:
            raise ValueError("activation requires approved status")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": target,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    def rollback(self, skill_id: str, version: int, *, provenance: Any) -> SkillRevision:
        inspection = self.inspect(skill_id)
        target = next((item for item in inspection.history if item.version == version), None)
        current = inspection.current
        if target is None or current is None:
            raise KeyError(f"unknown skill version: {skill_id}@{version}")
        if current.status is not SkillStatus.ACTIVE:
            raise ValueError("rollback requires an active skill")
        return self._records.append(
            target.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": SkillStatus.ROLLBACK,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    @staticmethod
    def _validate_transition(current: SkillRevision, target: SkillStatus) -> None:
        allowed = {
            SkillStatus.DRAFT: {SkillStatus.TESTING, SkillStatus.REJECTED},
            SkillStatus.TESTING: {SkillStatus.REVIEW_REQUIRED, SkillStatus.REJECTED},
            SkillStatus.REVIEW_REQUIRED: {SkillStatus.APPROVED, SkillStatus.REJECTED},
            SkillStatus.APPROVED: {SkillStatus.ACTIVE, SkillStatus.REJECTED},
            SkillStatus.ACTIVE: {SkillStatus.DEPRECATED},
            SkillStatus.ROLLBACK: {SkillStatus.REVIEW_REQUIRED, SkillStatus.DEPRECATED},
            SkillStatus.DEPRECATED: set(),
            SkillStatus.REJECTED: set(),
        }
        if target not in allowed[current.status]:
            raise ValueError(f"invalid skill transition: {current.status} -> {target}")


def _current(history: tuple[SkillRevision, ...]) -> SkillRevision:
    return max(history, key=lambda item: (item.version, item.created_at))
