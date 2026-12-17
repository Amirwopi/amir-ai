"""Bounded local/project research adapter with explicit roots."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .models import ContentTrust, ResearchEvidence, ResearchObjective, ResearchSource, SourceTrust
from .store import ResearchStore


@dataclass(frozen=True)
class LocalSearchLimits:
    max_files: int = 100
    max_file_bytes: int = 1_000_000
    max_matches: int = 200
    max_match_bytes: int = 20_000


class LocalResearchAdapter:
    """Search text files under caller-approved roots without executing content."""

    def __init__(
        self,
        store: ResearchStore,
        roots: list[Path] | tuple[Path, ...],
        *,
        limits: LocalSearchLimits | None = None,
    ) -> None:
        if not roots:
            raise ValueError("at least one allowed root is required")
        self.store = store
        self.roots = tuple(root.resolve() for root in roots)
        self.limits = limits or LocalSearchLimits()

    def search(self, objective: ResearchObjective, query: str) -> list[ResearchEvidence]:
        if not query.strip():
            raise ValueError("query must not be blank")
        matches = 0
        files_seen = 0
        evidence: list[ResearchEvidence] = []
        for root in self.roots:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if files_seen >= self.limits.max_files or matches >= self.limits.max_matches:
                    return evidence
                if not path.is_file() or _is_symlink_escape(path, root):
                    continue
                if path.stat().st_size > self.limits.max_file_bytes:
                    continue
                files_seen += 1
                try:
                    lines = path.read_text(encoding="utf-8").splitlines()
                except (OSError, UnicodeDecodeError):
                    continue
                source = self.store.add_source(
                    ResearchSource(
                        objective_id=objective.objective_id,
                        uri=path.as_uri(),
                        title=path.name,
                        adapter="local",
                        trust=SourceTrust.MEDIUM,
                        content_trust=ContentTrust.UNTRUSTED,
                        content_bytes=path.stat().st_size,
                        metadata={"root": str(root)},
                    )
                )
                for line_number, line in enumerate(lines, start=1):
                    if query.casefold() not in line.casefold():
                        continue
                    quote = line[: self.limits.max_match_bytes]
                    item = self.store.add_evidence(
                        ResearchEvidence(
                            objective_id=objective.objective_id,
                            source_id=source.source_id,
                            quote=quote,
                            locator=f"line:{line_number}",
                            content_trust=ContentTrust.UNTRUSTED,
                            metadata={"query": query},
                        )
                    )
                    evidence.append(item)
                    matches += 1
                    if matches >= self.limits.max_matches:
                        return evidence
        return evidence


def _is_symlink_escape(path: Path, root: Path) -> bool:
    try:
        return not path.resolve().is_relative_to(root)
    except OSError:
        return True
