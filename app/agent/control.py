"""Cooperative pause/cancel and ownership tokens for bounded execution."""

from __future__ import annotations

import os
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


class ControlToken:
    def __init__(self) -> None:
        self._pause = threading.Event()
        self._cancel = threading.Event()

    def pause(self) -> None:
        self._pause.set()

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def pause_requested(self) -> bool:
        return self._pause.is_set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()


@dataclass(frozen=True)
class OwnershipLease:
    owner_id: str
    lease_id: str
    expires_at: datetime

    @classmethod
    def create(cls, owner_id: str | None = None, *, seconds: float = 60.0) -> OwnershipLease:
        identity = owner_id or f"pid-{os.getpid()}-{uuid.uuid4().hex[:12]}"
        return cls(
            owner_id=identity,
            lease_id=uuid.uuid4().hex,
            expires_at=datetime.now(UTC) + timedelta(seconds=seconds),
        )

    def refreshed(self, *, seconds: float = 60.0) -> OwnershipLease:
        return OwnershipLease(
            owner_id=self.owner_id,
            lease_id=self.lease_id,
            expires_at=datetime.now(UTC) + timedelta(seconds=seconds),
        )

    def is_expired(self) -> bool:
        return datetime.now(UTC) >= self.expires_at
