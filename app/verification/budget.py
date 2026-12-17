"""Monotonic timeout and read-byte budget tracking."""

from __future__ import annotations

import time

from .errors import BudgetExceededError
from .models import VerificationBudget


class BudgetTracker:
    """Tracks one shared deadline and read-byte allowance for a verification batch."""

    def __init__(self, budget: VerificationBudget, *, deadline: float | None = None) -> None:
        self._deadline = (
            deadline if deadline is not None else time.monotonic() + budget.timeout_seconds
        )
        self._remaining_bytes = budget.max_bytes_read
        self._max_bytes = budget.max_bytes_read

    @property
    def deadline(self) -> float:
        return self._deadline

    @property
    def remaining_bytes(self) -> int:
        return self._remaining_bytes

    def remaining_seconds(self) -> float:
        return max(0.0, self._deadline - time.monotonic())

    def check_time(self) -> float:
        remaining = self.remaining_seconds()
        if remaining <= 0.0:
            raise BudgetExceededError("timeout", "verification timeout budget exhausted")
        return remaining

    def ensure_bytes(self, amount: int) -> None:
        if amount < 0:
            raise ValueError("byte amount must not be negative")
        if amount > self._remaining_bytes:
            raise BudgetExceededError(
                "max_bytes_read",
                f"read budget of {self._max_bytes} bytes exceeded",
            )

    def consume_bytes(self, amount: int) -> None:
        self.ensure_bytes(amount)
        self._remaining_bytes -= amount
