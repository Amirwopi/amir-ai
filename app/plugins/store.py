"""Append-only plugin lifecycle store with explicit approval and rollback gates."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.persistence import JsonlRecordStore

from .models import (
    PluginInspection,
    PluginIsolation,
    PluginPermission,
    PluginRevision,
    PluginStatus,
)


class PluginStore:
    """Versioned declarative plugin registry; registration never executes code."""

    def __init__(self, path: Path) -> None:
        self._records = JsonlRecordStore(path, PluginRevision)

    @property
    def path(self) -> Path:
        return self._records.path

    def events(self) -> list[PluginRevision]:
        return self._records.list_records()

    def inspect(self, plugin_id: str) -> PluginInspection:
        history = tuple(item for item in self.events() if item.plugin_id == plugin_id)
        if not history:
            raise KeyError(f"unknown plugin ID: {plugin_id}")
        return PluginInspection(
            plugin_id=plugin_id,
            current=_current(history),
            history=history,
        )

    def register(
        self,
        *,
        plugin_id: str,
        name: str,
        description: str,
        capabilities: Iterable[str],
        entrypoint: str,
        provenance: Any,
        permissions: Iterable[PluginPermission] = (),
        dependencies: Iterable[str] = (),
        test_refs: Iterable[str] = (),
        isolation: PluginIsolation = PluginIsolation.PROCESS,
        manifest_version: int = 1,
        metadata: Mapping[str, Any] | None = None,
    ) -> PluginRevision:
        if any(item.plugin_id == plugin_id for item in self.events()):
            raise ValueError(f"plugin already registered: {plugin_id}")
        revision = PluginRevision(
            plugin_id=plugin_id,
            version=1,
            name=name,
            description=description,
            capabilities=tuple(capabilities),
            permissions=tuple(permissions),
            dependencies=tuple(dependencies),
            entrypoint=entrypoint,
            manifest_version=manifest_version,
            isolation=isolation,
            test_refs=tuple(test_refs),
            provenance=provenance,
            metadata=dict(metadata or {}),
        )
        return self._records.append(revision)

    def revise(
        self,
        plugin_id: str,
        *,
        provenance: Any,
        name: str | None = None,
        description: str | None = None,
        capabilities: Iterable[str] | None = None,
        permissions: Iterable[PluginPermission] | None = None,
        dependencies: Iterable[str] | None = None,
        entrypoint: str | None = None,
        test_refs: Iterable[str] | None = None,
        isolation: PluginIsolation | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> PluginRevision:
        current = self.inspect(plugin_id).current
        if current is None:
            raise KeyError(f"unknown plugin ID: {plugin_id}")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "name": name if name is not None else current.name,
                    "description": description if description is not None else current.description,
                    "capabilities": tuple(capabilities)
                    if capabilities is not None
                    else current.capabilities,
                    "permissions": tuple(permissions)
                    if permissions is not None
                    else current.permissions,
                    "dependencies": tuple(dependencies)
                    if dependencies is not None
                    else current.dependencies,
                    "entrypoint": entrypoint if entrypoint is not None else current.entrypoint,
                    "test_refs": tuple(test_refs) if test_refs is not None else current.test_refs,
                    "isolation": isolation if isolation is not None else current.isolation,
                    "metadata": dict(metadata) if metadata is not None else current.metadata,
                    "status": PluginStatus.DRAFT,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    def transition(
        self, plugin_id: str, target: PluginStatus, *, provenance: Any
    ) -> PluginRevision:
        current = self.inspect(plugin_id).current
        if current is None:
            raise KeyError(f"unknown plugin ID: {plugin_id}")
        self._validate_transition(current, target)
        if target is PluginStatus.TESTING and not current.test_refs:
            raise ValueError("testing requires test references")
        if target is PluginStatus.APPROVED and current.isolation is PluginIsolation.NONE:
            raise ValueError("approved plugins require process or container isolation")
        if target is PluginStatus.APPROVED and current.status is not PluginStatus.REVIEW_REQUIRED:
            raise ValueError("approval requires review_required status")
        if target is PluginStatus.ACTIVE and current.status is not PluginStatus.APPROVED:
            raise ValueError("activation requires approved status")
        return self._records.append(
            current.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": target,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    def rollback(self, plugin_id: str, version: int, *, provenance: Any) -> PluginRevision:
        inspection = self.inspect(plugin_id)
        target = next((item for item in inspection.history if item.version == version), None)
        current = inspection.current
        if target is None or current is None:
            raise KeyError(f"unknown plugin version: {plugin_id}@{version}")
        if current.status is not PluginStatus.ACTIVE:
            raise ValueError("rollback requires an active plugin")
        return self._records.append(
            target.model_copy(
                update={
                    "revision_id": str(uuid.uuid4()),
                    "version": current.version + 1,
                    "status": PluginStatus.ROLLBACK,
                    "provenance": provenance,
                    "created_at": datetime.now(UTC),
                    "supersedes_version": current.version,
                }
            )
        )

    @staticmethod
    def _validate_transition(current: PluginRevision, target: PluginStatus) -> None:
        allowed = {
            PluginStatus.DRAFT: {PluginStatus.TESTING, PluginStatus.REJECTED},
            PluginStatus.TESTING: {PluginStatus.REVIEW_REQUIRED, PluginStatus.REJECTED},
            PluginStatus.REVIEW_REQUIRED: {PluginStatus.APPROVED, PluginStatus.REJECTED},
            PluginStatus.APPROVED: {PluginStatus.ACTIVE, PluginStatus.REJECTED},
            PluginStatus.ACTIVE: {PluginStatus.DEPRECATED},
            PluginStatus.ROLLBACK: {PluginStatus.REVIEW_REQUIRED, PluginStatus.DEPRECATED},
            PluginStatus.DEPRECATED: set(),
            PluginStatus.REJECTED: set(),
        }
        if target not in allowed[current.status]:
            raise ValueError(f"invalid plugin transition: {current.status} -> {target}")


def _current(history: tuple[PluginRevision, ...]) -> PluginRevision:
    return max(history, key=lambda item: (item.version, item.created_at))
