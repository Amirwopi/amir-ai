"""Crash-tolerant append-only JSONL storage used by domain repositories."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_RECORD = TypeVar("_RECORD", bound=BaseModel)


class CorruptEventError(RuntimeError):
    """A complete non-empty JSONL record is malformed or schema-invalid."""


class DuplicateRecordError(RuntimeError):
    """A record ID already exists in an append-only store."""


class StoreStats(BaseModel):
    records: int = 0
    corrupt_records: int = 0
    truncated_tail: bool = False


class EventRecord(BaseModel):
    """Canonical append-only event envelope."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str = Field(min_length=1)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    schema_version: int = Field(default=1, ge=1)
    correlation_id: str | None = None
    causation_id: str | None = None
    task_id: str | None = None
    session_id: str | None = None
    provenance: str = Field(default="application", min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class JsonlRecordStore(Generic[_RECORD]):
    """Append-only JSONL store with bounded-memory iteration and tail recovery.

    A final unterminated or invalid JSON line is treated as an interrupted write
    and ignored by default. Complete malformed records raise, preventing silent
    loss of historical data. Every append flushes and fsyncs the file while the
    process and sidecar lock are held.
    """

    def __init__(self, path: Path, model: type[_RECORD]) -> None:
        self.path = path
        self.model = model
        self.lock_path = path.with_suffix(path.suffix + ".lock")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._thread_lock = threading.RLock()

    @contextmanager
    def _locked(self) -> Iterator[None]:
        with self._thread_lock:
            _initialize_lock_file(self.lock_path)
            with self.lock_path.open("r+b") as lock_file:
                _lock_file(lock_file)
                try:
                    yield
                finally:
                    _unlock_file(lock_file)

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        """Hold the cross-process store lock for a compound read/write operation."""

        with self._locked():
            yield

    def append(self, record: _RECORD) -> _RECORD:
        with self._locked():
            return self.append_unlocked(record)

    def append_unlocked(self, record: _RECORD) -> _RECORD:
        self._recover_incomplete_tail()
        record_id = getattr(record, "event_id", None) or getattr(record, "record_id", None)
        if record_id is not None and any(
            getattr(existing, "event_id", None) == record_id
            or getattr(existing, "record_id", None) == record_id
            for existing in self.iter_records()
        ):
            raise DuplicateRecordError(f"record ID already exists: {record_id}")
        encoded = json.dumps(
            record.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(encoded + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        return record

    def iter_records(self, *, recover_tail: bool = True) -> Iterator[_RECORD]:
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as stream:
            line_number = 0
            while True:
                line = stream.readline()
                if not line:
                    return
                line_number += 1
                if not line.strip():
                    continue
                try:
                    raw = json.loads(line)
                    yield self.model.model_validate(raw)
                except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
                    is_incomplete_tail = not line.endswith("\n")
                    if recover_tail and is_incomplete_tail:
                        return
                    raise CorruptEventError(
                        f"invalid {self.model.__name__} record at line {line_number}"
                    ) from exc

    def list_records(self) -> list[_RECORD]:
        return list(self.iter_records())

    def stats(self) -> StoreStats:
        """Return a bounded health snapshot without repairing or mutating the store."""
        if not self.path.exists():
            return StoreStats()
        records = 0
        corrupt_records = 0
        truncated_tail = False
        with self.path.open("r", encoding="utf-8") as stream:
            while True:
                line = stream.readline()
                if not line:
                    break
                if not line.strip():
                    continue
                try:
                    self.model.model_validate(json.loads(line))
                except (json.JSONDecodeError, ValidationError, TypeError, ValueError):
                    if not line.endswith("\\n"):
                        truncated_tail = True
                        break
                    corrupt_records += 1
                else:
                    records += 1
        return StoreStats(
            records=records,
            corrupt_records=corrupt_records,
            truncated_tail=truncated_tail,
        )

    def _recover_incomplete_tail(self) -> None:
        if not self.path.exists() or self.path.stat().st_size == 0:
            return
        with self.path.open("rb+") as stream:
            content = stream.read()
            if content.endswith(b"\n"):
                return
            last_newline = content.rfind(b"\n")
            stream.seek(last_newline + 1)
            tail = stream.read()
            try:
                self.model.model_validate(json.loads(tail))
            except (json.JSONDecodeError, ValidationError, TypeError, ValueError):
                stream.truncate(last_newline + 1)
            else:
                stream.seek(0, 2)
                stream.write(b"\n")
            stream.flush()
            os.fsync(stream.fileno())

    def backup(self, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with self._locked():
            if not self.path.exists():
                destination.write_text("", encoding="utf-8")
            else:
                _atomic_copy(self.path, destination)
        return destination

    def restore(self, source: Path) -> None:
        if not source.is_file():
            raise FileNotFoundError(source)
        # Validate before replacing canonical data; never restore malformed input.
        candidate = list(JsonlRecordStore(source, self.model).iter_records(recover_tail=False))
        del candidate
        with self._locked():
            _atomic_copy(source, self.path)


class EventStore(JsonlRecordStore[EventRecord]):
    """Named event-store facade over the generic canonical JSONL store."""

    def __init__(self, path: Path) -> None:
        super().__init__(path, EventRecord)

    def append_event(self, **kwargs: Any) -> EventRecord:
        return self.append(EventRecord(**kwargs))

    def for_task(self, task_id: str) -> Iterator[EventRecord]:
        return (event for event in self.iter_records() if event.task_id == task_id)


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as target, source.open("rb") as origin:
            while chunk := origin.read(1024 * 1024):
                target.write(chunk)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _initialize_lock_file(path: Path) -> None:
    """Create a one-byte lock file without racing concurrent Windows creators."""

    if path.exists() and path.stat().st_size >= 1:
        return
    try:
        with path.open("x", encoding="ascii") as stream:
            stream.write("0")
    except FileExistsError:
        pass
    if path.stat().st_size == 0:
        with path.open("ab") as stream:
            stream.write(b"0")
            stream.flush()
            os.fsync(stream.fileno())


def _lock_file(stream: Any) -> None:
    if os.name == "nt":
        import msvcrt

        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
    else:
        import fcntl

        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)


def _unlock_file(stream: Any) -> None:
    if os.name == "nt":
        import msvcrt

        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
