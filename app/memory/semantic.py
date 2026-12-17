"""Replaceable local embeddings and a rebuildable derived semantic index."""

from __future__ import annotations

import hashlib
import math
import os
import re
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from .models import MemoryEvent, MemoryHit, MemoryKind, PrivacyClass
from .store import MemoryStore


class EmbeddingProvider(Protocol):
    """Minimal provider boundary for local or injected embedding implementations."""

    @property
    def model_id(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    def embed(self, text: str) -> tuple[float, ...]: ...


class DeterministicHashEmbedder:
    """Dependency-free deterministic baseline, not a quality semantic model."""

    def __init__(self, *, dimension: int = 64, model_id: str = "hash-v1") -> None:
        if dimension < 2:
            raise ValueError("embedding dimension must be at least 2")
        self._dimension = dimension
        self._model_id = model_id

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, text: str) -> tuple[float, ...]:
        vector = [0.0] * self.dimension
        tokens = re.findall(r"[\w]+", text.casefold())
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        magnitude = math.sqrt(sum(value * value for value in vector))
        if magnitude == 0:
            return tuple(vector)
        return tuple(value / magnitude for value in vector)


class SemanticIndexEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_id: str
    record_id: str
    embedding: tuple[float, ...]
    model_id: str
    dimension: int = Field(ge=2)
    kind: MemoryKind
    metadata: dict[str, Any] = Field(default_factory=dict)
    privacy: PrivacyClass
    created_at: datetime


class SemanticIndexSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    model_id: str
    dimension: int = Field(ge=2)
    rebuilt_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    entries: list[SemanticIndexEntry] = Field(default_factory=list)


class SemanticIndex:
    """Persisted derived index that can always be rebuilt from ``MemoryStore``."""

    def __init__(
        self,
        memory: MemoryStore,
        path: Path,
        *,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self.memory = memory
        self.path = path
        self.embedder = embedder or DeterministicHashEmbedder()
        self._snapshot: SemanticIndexSnapshot | None = None
        self._load_if_compatible()

    def rebuild(self) -> SemanticIndexSnapshot:
        entries = [
            self._entry(event) for event in self.memory.current(include_expired=False).values()
        ]
        entries.sort(key=lambda entry: entry.memory_id)
        snapshot = SemanticIndexSnapshot(
            model_id=self.embedder.model_id,
            dimension=self.embedder.dimension,
            entries=entries,
        )
        self._save(snapshot)
        return snapshot

    def update(self) -> SemanticIndexSnapshot:
        current = self.memory.current(include_expired=False)
        previous = {entry.memory_id: entry for entry in self.snapshot().entries}
        entries: list[SemanticIndexEntry] = []
        for memory_id, event in current.items():
            cached = previous.get(memory_id)
            if cached is not None and cached.record_id == event.record_id:
                entries.append(cached)
            else:
                entries.append(self._entry(event))
        entries.sort(key=lambda entry: entry.memory_id)
        snapshot = SemanticIndexSnapshot(
            model_id=self.embedder.model_id,
            dimension=self.embedder.dimension,
            entries=entries,
        )
        self._save(snapshot)
        return snapshot

    def snapshot(self) -> SemanticIndexSnapshot:
        if self._snapshot is None:
            return self.rebuild()
        return self._snapshot

    def query(
        self,
        text: str,
        *,
        metadata: Mapping[str, Any] | None = None,
        kind: MemoryKind | None = None,
        top_k: int = 10,
        include_sensitive: bool = False,
    ) -> list[MemoryHit]:
        if top_k < 1:
            raise ValueError("top_k must be positive")
        query_vector = self.embedder.embed(text)
        requested = dict(metadata or {})
        hits: list[MemoryHit] = []
        for entry in self.snapshot().entries:
            if entry.privacy is PrivacyClass.SENSITIVE and not include_sensitive:
                continue
            if kind is not None and entry.kind is not kind:
                continue
            if not all(entry.metadata.get(key) == value for key, value in requested.items()):
                continue
            similarity = _cosine(query_vector, entry.embedding)
            score = max(0.0, min(1.0, (similarity + 1.0) / 2.0))
            memory = self.memory.current(include_expired=False).get(entry.memory_id)
            if memory is None:
                continue
            attribution = ("embedding", self.embedder.model_id)
            if requested:
                attribution += ("metadata",)
            if kind is not None:
                attribution += ("kind",)
            hits.append(MemoryHit(memory=memory, score=score, attribution=attribution))
        hits.sort(key=lambda hit: (hit.score, hit.memory.created_at), reverse=True)
        return hits[:top_k]

    def _entry(self, event: MemoryEvent) -> SemanticIndexEntry:
        embedding = self.embedder.embed(event.content)
        if len(embedding) != self.embedder.dimension:
            raise ValueError("embedding provider returned an unexpected dimension")
        return SemanticIndexEntry(
            memory_id=event.memory_id,
            record_id=event.record_id,
            embedding=embedding,
            model_id=self.embedder.model_id,
            dimension=self.embedder.dimension,
            kind=event.kind,
            metadata=event.metadata,
            privacy=event.privacy,
            created_at=event.created_at,
        )

    def _load_if_compatible(self) -> None:
        if not self.path.is_file():
            return
        try:
            snapshot = SemanticIndexSnapshot.model_validate_json(
                self.path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return
        if (
            snapshot.model_id == self.embedder.model_id
            and snapshot.dimension == self.embedder.dimension
        ):
            self._snapshot = snapshot

    def _save(self, snapshot: SemanticIndexSnapshot) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(prefix=f".{self.path.name}.", dir=self.path.parent)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(snapshot.model_dump_json(indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        self._snapshot = snapshot


def _cosine(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    if len(left) != len(right):
        raise ValueError("embedding dimensions do not match")
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True)) / (left_norm * right_norm)
