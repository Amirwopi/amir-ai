"""Durable application-owned persistence primitives."""

from .diagnostics import (
    StorageAccessReport,
    StoragePathCheck,
    StoragePathKind,
    inspect_storage_access,
)
from .jsonl import (
    CorruptEventError,
    DuplicateRecordError,
    EventRecord,
    EventStore,
    JsonlRecordStore,
    StoreStats,
)

__all__ = [
    "StorageAccessReport",
    "StoragePathCheck",
    "StoragePathKind",
    "inspect_storage_access",
    "CorruptEventError",
    "DuplicateRecordError",
    "EventRecord",
    "EventStore",
    "JsonlRecordStore",
    "StoreStats",
]
