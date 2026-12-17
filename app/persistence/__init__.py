"""Durable application-owned persistence primitives."""

from .jsonl import (
    CorruptEventError,
    DuplicateRecordError,
    EventRecord,
    EventStore,
    JsonlRecordStore,
    StoreStats,
)

__all__ = [
    "CorruptEventError",
    "DuplicateRecordError",
    "EventRecord",
    "EventStore",
    "JsonlRecordStore",
    "StoreStats",
]
