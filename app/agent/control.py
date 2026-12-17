"""Cooperative pause/cancel and ownership tokens for bounded execution."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass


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

    @classmethod
    def create(cls, owner_id: str) -> OwnershipLease:
        return cls(owner_id=owner_id, lease_id=uuid.uuid4().hex)
