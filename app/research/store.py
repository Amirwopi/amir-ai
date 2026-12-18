"""Append-only research records and boundary validation."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from app.persistence import JsonlRecordStore

from .models import (
    ResearchCitation,
    ResearchEvidence,
    ResearchObjective,
    ResearchRun,
    ResearchSource,
)


class ResearchStore:
    """Canonical research history; content is data and never executable."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._objectives = JsonlRecordStore(root / "objectives.jsonl", ResearchObjective)
        self._sources = JsonlRecordStore(root / "sources.jsonl", ResearchSource)
        self._evidence = JsonlRecordStore(root / "evidence.jsonl", ResearchEvidence)
        self._citations = JsonlRecordStore(root / "citations.jsonl", ResearchCitation)
        self._runs = JsonlRecordStore(root / "runs.jsonl", ResearchRun)

    def add_objective(self, objective: ResearchObjective) -> ResearchObjective:
        return self._objectives.append(objective)

    def add_source(self, source: ResearchSource) -> ResearchSource:
        objective = self.objective(source.objective_id)
        if source.content_bytes > objective.max_content_bytes:
            raise ValueError("source exceeds objective content limit")
        if len(self.sources(source.objective_id)) >= objective.max_sources:
            raise ValueError("objective source limit exceeded")
        return self._sources.append(source)

    def add_evidence(self, evidence: ResearchEvidence) -> ResearchEvidence:
        self.objective(evidence.objective_id)
        if not any(
            item.source_id == evidence.source_id for item in self.sources(evidence.objective_id)
        ):
            raise KeyError(f"unknown source ID: {evidence.source_id}")
        return self._evidence.append(evidence)

    def add_citation(self, citation: ResearchCitation) -> ResearchCitation:
        self.objective(citation.objective_id)
        if not any(
            item.evidence_id == citation.evidence_id
            for item in self.evidence(citation.objective_id)
        ):
            raise KeyError(f"unknown evidence ID: {citation.evidence_id}")
        return self._citations.append(citation)

    def add_run(self, run: ResearchRun) -> ResearchRun:
        self.objective(run.objective_id)
        return self._runs.append(run)

    def objective(self, objective_id: str) -> ResearchObjective:
        item = next(
            (item for item in self._objectives.list_records() if item.objective_id == objective_id),
            None,
        )
        if item is None:
            raise KeyError(f"unknown objective ID: {objective_id}")
        return item

    def objectives(self, *, limit: int = 100) -> list[ResearchObjective]:
        """List stored objectives, newest-created first, bounded by ``limit``."""

        if limit < 1:
            raise ValueError("limit must be positive")
        records = self._objectives.list_records()
        return list(reversed(records[-limit:]))

    def sources(self, objective_id: str) -> list[ResearchSource]:
        return [item for item in self._sources.list_records() if item.objective_id == objective_id]

    def evidence(self, objective_id: str) -> list[ResearchEvidence]:
        return [item for item in self._evidence.list_records() if item.objective_id == objective_id]

    def citations(self, objective_id: str) -> list[ResearchCitation]:
        return [
            item for item in self._citations.list_records() if item.objective_id == objective_id
        ]

    def runs(self, objective_id: str) -> list[ResearchRun]:
        return [item for item in self._runs.list_records() if item.objective_id == objective_id]

    def all_records(self) -> Iterable[object]:
        yield from self._objectives.list_records()
        yield from self._sources.list_records()
        yield from self._evidence.list_records()
        yield from self._citations.list_records()
        yield from self._runs.list_records()
