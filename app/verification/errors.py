"""Verification subsystem exceptions."""

from __future__ import annotations


class VerificationError(Exception):
    """Base class for deterministic verification failures."""


class BudgetExceededError(VerificationError):
    """A timeout or read-byte budget prevented a conclusive evaluation."""

    def __init__(self, limit: str, message: str) -> None:
        self.limit = limit
        super().__init__(message)


class PathBoundaryError(VerificationError):
    """A resolved target escaped the configured workspace root."""


class ProcessNotAllowedError(VerificationError):
    """A process runner refused a command outside its explicit allowlist."""
