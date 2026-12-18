"""Versioned procedural memory with explicit promotion and verification links."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import JsonlRecordStore

from .models import MemoryProvenance


class ProcedureStatus(StrEnum):
    DRAFT = "draft"
    REVIEW_REQUIRED = "review_required"
    ACTIVE = "active"
    DEPRECATED = "deprecated"


class ConflictKind(StrEnum):
    PRECONDITION = "precondition"
    OUTCOME = "outcome"
    STEPS = "steps"


class ProcedureConflict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    procedure_id: str
    left_revision_id: str
    right_revision_id: str
    kind: ConflictKind
    detail: str
    requires_human_review: bool = True


class ProcedureRevision(BaseModel):
    """Immutable procedure revision stored in canonical JSONL history."""

    model_config = ConfigDict(extra="forbid")

    revision_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    procedure_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=100_000)
    steps: tuple[str, ...] = Field(min_length=1)
    preconditions: tuple[str, ...] = ()
    expected_outcomes: tuple[str, ...] = ()
    known_failures: tuple[str, ...] = ()
    verification_refs: tuple[str, ...] = ()
    status: ProcedureStatus = ProcedureStatus.DRAFT
    provenance: MemoryProvenance
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    supersedes_version: int | None = Field(default=None, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProcedureInspection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    procedure_id: str
    current: ProcedureRevision | None = None
    history: tuple[ProcedureRevision, ...] = ()


class ProcedureStore:
    """Append-only procedure revisions with explicit version and status rules."""

    def __init__(self, path: Path) -> None:
        self._records = JsonlRecordStore(path, ProcedureRevision)

    @property
    def path(self) -> Path:
        return self._records.path

    def events(self) -> list[ProcedureRevision]:
        return self._records.list_records()

    def inspect(self, procedure_id: str) -> ProcedureInspection:
        history = tuple(
            revision for revision in self.events() if revision.procedure_id == procedure_id
        )
        if not history:
            raise KeyError(f"unknown procedure ID: {procedure_id}")
        return ProcedureInspection(
            procedure_id=procedure_id,
            current=_current_revision(history),
            history=history,
        )

    def current(self) -> dict[str, ProcedureRevision]:
        grouped: dict[str, list[ProcedureRevision]] = {}
        for revision in self.events():
            grouped.setdefault(revision.procedure_id, []).append(revision)
        return {
            procedure_id: _current_revision(history)
            for procedure_id, history in grouped.items()
            if _current_revision(history) is not None
        }

    def create(
        self,
        *,
        name: str,
        description: str,
        steps: Iterable[str],
        provenance: MemoryProvenance,
        procedure_id: str | None = None,
        preconditions: Iterable[str] = (),
        expected_outcomes: Iterable[str] = (),
        known_failures: Iterable[str] = (),
        verification_refs: Iterable[str] = (),
        metadata: Mapping[str, Any] | None = None,
    ) -> ProcedureRevision:
        procedure = ProcedureRevision(
            procedure_id=procedure_id or str(uuid.uuid4()),
            version=1,
            name=name,
            description=description,
            steps=tuple(steps),
            preconditions=tuple(preconditions),
            expected_outcomes=tuple(expected_outcomes),
            known_failures=tuple(known_failures),
            verification_refs=tuple(verification_refs),
            provenance=provenance,
            metadata=dict(metadata or {}),
        )
        if not procedure.steps:
            raise ValueError("procedure must contain at least one step")
        return self._records.append(procedure)

    def revise(
        self,
        procedure_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        steps: Iterable[str] | None = None,
        provenance: MemoryProvenance,
        preconditions: Iterable[str] | None = None,
        expected_outcomes: Iterable[str] | None = None,
        known_failures: Iterable[str] | None = None,
        verification_refs: Iterable[str] | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> ProcedureRevision:
        current = self.inspect(procedure_id).current
        if current is None:
            raise KeyError(f"unknown procedure ID: {procedure_id}")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "name": name if name is not None else current.name,
                    "description": description if description is not None else current.description,
                    "steps": tuple(steps) if steps is not None else current.steps,
                    "preconditions": tuple(preconditions)
                    if preconditions is not None
                    else current.preconditions,
                    "expected_outcomes": tuple(expected_outcomes)
                    if expected_outcomes is not None
                    else current.expected_outcomes,
                    "known_failures": tuple(known_failures)
                    if known_failures is not None
                    else current.known_failures,
                    "verification_refs": tuple(verification_refs)
                    if verification_refs is not None
                    else current.verification_refs,
                    "status": ProcedureStatus.DRAFT,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                    "metadata": dict(metadata) if metadata is not None else current.metadata,
                }
            )
        )

    def activate(
        self,
        procedure_id: str,
        *,
        verification_refs: Iterable[str],
        provenance: MemoryProvenance | None = None,
    ) -> ProcedureRevision:
        current = self.inspect(procedure_id).current
        if current is None:
            raise KeyError(f"unknown procedure ID: {procedure_id}")
        refs = tuple(verification_refs)
        if not refs:
            raise ValueError("activation requires at least one verification reference")
        if not current.preconditions:
            raise ValueError("activation requires explicit preconditions")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": ProcedureStatus.ACTIVE,
                    "verification_refs": refs,
                    "provenance": provenance if provenance is not None else current.provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    def conflicts(self, procedure_id: str) -> tuple[ProcedureConflict, ...]:
        inspection = self.inspect(procedure_id)
        conflicts: list[ProcedureConflict] = []
        history = inspection.history
        for left, right in zip(history, history[1:], strict=False):
            if (
                set(left.preconditions).isdisjoint(right.preconditions)
                and left.preconditions
                and right.preconditions
            ):
                conflicts.append(
                    ProcedureConflict(
                        procedure_id=procedure_id,
                        left_revision_id=left.revision_id,
                        right_revision_id=right.revision_id,
                        kind=ConflictKind.PRECONDITION,
                        detail="successive revisions declare disjoint preconditions",
                    )
                )
            if (
                set(left.expected_outcomes).isdisjoint(right.expected_outcomes)
                and left.expected_outcomes
                and right.expected_outcomes
            ):
                conflicts.append(
                    ProcedureConflict(
                        procedure_id=procedure_id,
                        left_revision_id=left.revision_id,
                        right_revision_id=right.revision_id,
                        kind=ConflictKind.OUTCOME,
                        detail="successive revisions declare disjoint expected outcomes",
                    )
                )
            if left.steps != right.steps and left.status is ProcedureStatus.ACTIVE:
                conflicts.append(
                    ProcedureConflict(
                        procedure_id=procedure_id,
                        left_revision_id=left.revision_id,
                        right_revision_id=right.revision_id,
                        kind=ConflictKind.STEPS,
                        detail="active procedure steps changed in a later revision",
                    )
                )
        return tuple(conflicts)

    def mark_review_required(
        self, procedure_id: str, *, provenance: MemoryProvenance
    ) -> ProcedureRevision:
        current = self.inspect(procedure_id).current
        if current is None:
            raise KeyError(f"unknown procedure ID: {procedure_id}")
        if not self.conflicts(procedure_id):
            raise ValueError("procedure has no detected conflict")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": ProcedureStatus.REVIEW_REQUIRED,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    def deprecate(self, procedure_id: str, *, provenance: MemoryProvenance) -> ProcedureRevision:
        current = self.inspect(procedure_id).current
        if current is None:
            raise KeyError(f"unknown procedure ID: {procedure_id}")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": ProcedureStatus.DEPRECATED,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    def rollback(
        self,
        procedure_id: str,
        *,
        to_version: int,
        provenance: MemoryProvenance,
    ) -> ProcedureRevision:
        """Append a new ACTIVE revision restoring an earlier verified ACTIVE revision.

        History is never rewritten. The target must be an earlier revision that was
        itself ACTIVE with preconditions and verification references, so rollback can
        never reactivate content that was not previously promoted through the guard.
        """

        with self._records.exclusive():
            history = tuple(
                revision
                for revision in self._records.list_records()
                if revision.procedure_id == procedure_id
            )
            if not history:
                raise KeyError(f"unknown procedure ID: {procedure_id}")
            current = _current_revision(history)
            assert current is not None
            targets = [revision for revision in history if revision.version == to_version]
            if not targets:
                raise KeyError(f"unknown procedure version: {to_version}")
            target = targets[0]
            if target.version >= current.version:
                raise ValueError("rollback target must be an earlier version")
            if target.status is not ProcedureStatus.ACTIVE:
                raise ValueError("rollback target must be a previously ACTIVE revision")
            if not target.preconditions or not target.verification_refs:
                raise ValueError("rollback target must have preconditions and verification refs")
            restored = target.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": ProcedureStatus.ACTIVE,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                    "metadata": {
                        **target.metadata,
                        "rolled_back_from_version": current.version,
                        "rolled_back_to_version": target.version,
                    },
                }
            )
            return self._records.append_unlocked(restored)


def _current_revision(
    history: tuple[ProcedureRevision, ...] | list[ProcedureRevision],
) -> ProcedureRevision | None:
    if not history:
        return None
    return max(history, key=lambda revision: (revision.version, revision.created_at))
