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
    ACTIVE = "active"
    DEPRECATED = "deprecated"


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

    def activate(self, procedure_id: str, *, verification_refs: Iterable[str]) -> ProcedureRevision:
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


def _current_revision(
    history: tuple[ProcedureRevision, ...] | list[ProcedureRevision],
) -> ProcedureRevision | None:
    if not history:
        return None
    return max(history, key=lambda revision: (revision.version, revision.created_at))
