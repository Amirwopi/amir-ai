"""Atomic task checkpoints and conservative interrupted-operation recovery."""

from __future__ import annotations

import os
import tempfile
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import EventRecord, EventStore


class ResumeDecision(StrEnum):
    RESUME_PENDING = "resume_pending"
    INSPECT_INTERRUPTED = "inspect_interrupted"
    RESTART_REPEATABLE = "restart_repeatable"
    REQUIRE_HUMAN_REVIEW = "require_human_review"


class CheckpointClaimError(RuntimeError):
    """Another live executor owns the checkpoint."""


#: ``OwnershipLease.create`` (app.agent.control) issues owner IDs of the form
#: ``pid-<pid>-<random>``. The PID suffix is what allows same-host recovery to
#: distinguish a crashed lease holder from a live one.
_OWNER_PID_PREFIX = "pid-"


def lease_owner_pid(owner_id: str | None) -> int | None:
    """Return the embedded process ID for application-issued owner IDs."""

    if not owner_id or not owner_id.startswith(_OWNER_PID_PREFIX):
        return None
    remainder = owner_id[len(_OWNER_PID_PREFIX) :]
    pid_text = remainder.split("-", 1)[0]
    if not pid_text.isdigit():
        return None
    pid = int(pid_text)
    return pid if pid > 0 else None


def process_is_alive(pid: int) -> bool:
    """Best-effort same-host process liveness probe.

    POSIX uses signal 0. Windows cannot use ``os.kill(pid, 0)`` safely because
    it terminates the target process, so it queries the process exit state via
    the Win32 API instead. A live-but-unreadable process counts as alive.
    """

    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def lease_holder_is_stale(record: CheckpointRecord) -> bool:
    """Whether a checkpoint lease can no longer be held by a live executor.

    A lease is stale when it has expired, or when its owner is an
    application-issued ``pid-`` identity whose process provably no longer
    exists on this host. Owner IDs issued by other tooling carry no PID and are
    only stale once expired, keeping foreign lease semantics untouched.
    """

    if record.owner_id is None:
        return True
    if record.lease_expires_at is not None and record.lease_expires_at <= datetime.now(UTC):
        return True
    pid = lease_owner_pid(record.owner_id)
    if pid is None:
        return False
    return not process_is_alive(pid)


class CheckpointRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    task_id: str = Field(min_length=1)
    schema_version: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_completed_step_id: str | None = None
    pending_step_ids: list[str] = Field(default_factory=list)
    active_step_id: str | None = None
    active_step_started_at: datetime | None = None
    active_step_repeatable: bool = False
    completed_outputs: dict[str, Any] = Field(default_factory=dict)
    recovery_notes: list[str] = Field(default_factory=list)
    source_event_id: str | None = None
    active_operation_id: str | None = None
    active_idempotency_key: str | None = None
    completed_operation_ids: dict[str, str] = Field(default_factory=dict)
    completed_idempotency_keys: dict[str, str] = Field(default_factory=dict)
    budget_usage: dict[str, Any] = Field(default_factory=dict)
    owner_id: str | None = None
    lease_id: str | None = None
    lease_expires_at: datetime | None = None

    def resume_decision(self) -> ResumeDecision:
        if self.active_step_id is None:
            return ResumeDecision.RESUME_PENDING
        if self.active_step_repeatable:
            return ResumeDecision.RESTART_REPEATABLE
        return ResumeDecision.INSPECT_INTERRUPTED


class CheckpointStore:
    """One atomic JSON checkpoint per task, with checkpoint events in the event store."""

    def __init__(self, directory: Path, events: EventStore) -> None:
        self.directory = directory
        self.events = events
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, checkpoint: CheckpointRecord) -> CheckpointRecord:
        with self.events.exclusive():
            return self._save_unlocked(checkpoint)

    def claim(
        self,
        checkpoint: CheckpointRecord,
        *,
        owner_id: str,
        lease_id: str,
        lease_expires_at: datetime,
    ) -> CheckpointRecord:
        """Atomically claim a task checkpoint across processes."""

        if lease_expires_at <= datetime.now(UTC):
            raise CheckpointClaimError("checkpoint lease must expire in the future")
        with self.events.exclusive():
            path = self._path(checkpoint.task_id)
            if path.exists():
                current = CheckpointRecord.model_validate_json(path.read_text(encoding="utf-8"))
                if (
                    current.owner_id is not None
                    and (current.owner_id != owner_id or current.lease_id != lease_id)
                    and not lease_holder_is_stale(current)
                ):
                    raise CheckpointClaimError(
                        "task checkpoint is owned by another active executor"
                    )
                checkpoint = current
            claimed = checkpoint.model_copy(
                update={
                    "owner_id": owner_id,
                    "lease_id": lease_id,
                    "lease_expires_at": lease_expires_at,
                }
            )
            return self._save_unlocked(claimed)

    def save_owned(
        self,
        checkpoint: CheckpointRecord,
        *,
        owner_id: str,
        lease_id: str,
        lease_expires_at: datetime,
    ) -> CheckpointRecord:
        """Persist a checkpoint only while the caller still holds its live lease."""

        with self.events.exclusive():
            path = self._path(checkpoint.task_id)
            if not path.exists():
                raise CheckpointClaimError("task checkpoint lease is no longer valid")
            current = CheckpointRecord.model_validate_json(path.read_text(encoding="utf-8"))
            if (
                current.owner_id != owner_id
                or current.lease_id != lease_id
                or current.lease_expires_at is None
                or current.lease_expires_at <= datetime.now(UTC)
                or lease_expires_at <= datetime.now(UTC)
            ):
                raise CheckpointClaimError("task checkpoint lease is no longer valid")
            if lease_expires_at <= datetime.now(UTC):
                raise CheckpointClaimError("checkpoint lease must expire in the future")
            updated = checkpoint.model_copy(
                update={
                    "owner_id": owner_id,
                    "lease_id": lease_id,
                    "lease_expires_at": lease_expires_at,
                }
            )
            return self._save_unlocked(updated)

    def _save_unlocked(self, checkpoint: CheckpointRecord) -> CheckpointRecord:
        # Canonical-first transactional ordering: the checkpoint event leads the
        # derived document, and both durable writes happen under the store lock.
        # A crash between the event append and the file write leaves a
        # MISSING_CHECKPOINT mismatch that RecoveryController reports for human
        # reconciliation; the canonical event history is never behind the
        # derived index, so state is always rebuildable from records.
        event = self.events.append_unlocked(
            EventRecord(
                event_type="task.checkpoint_recorded",
                task_id=checkpoint.task_id,
                payload={
                    "checkpoint_id": checkpoint.checkpoint_id,
                    "active_step_id": checkpoint.active_step_id,
                    "last_completed_step_id": checkpoint.last_completed_step_id,
                    "resume_decision": checkpoint.resume_decision().value,
                    "active_operation_id": checkpoint.active_operation_id,
                    "active_idempotency_key": checkpoint.active_idempotency_key,
                    "completed_operation_ids": checkpoint.completed_operation_ids,
                    "completed_idempotency_keys": checkpoint.completed_idempotency_keys,
                    "owner_id": checkpoint.owner_id,
                    "lease_id": checkpoint.lease_id,
                    "lease_expires_at": checkpoint.lease_expires_at,
                },
            )
        )
        persisted = checkpoint.model_copy(update={"source_event_id": event.event_id})
        _atomic_write(self._path(checkpoint.task_id), persisted.model_dump_json(indent=None))
        return persisted

    def load(self, task_id: str) -> CheckpointRecord:
        path = self._path(task_id)
        with path.open("r", encoding="utf-8") as stream:
            return CheckpointRecord.model_validate_json(stream.read())

    def exists(self, task_id: str) -> bool:
        return self._path(task_id).is_file()

    def delete(self, task_id: str) -> None:
        self._path(task_id).unlink(missing_ok=True)

    def _path(self, task_id: str) -> Path:
        safe = "".join(
            character for character in task_id if character.isalnum() or character in "-_"
        )
        if not safe:
            raise ValueError("task ID cannot produce a safe checkpoint filename")
        return self.directory / f"{safe}.json"


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
