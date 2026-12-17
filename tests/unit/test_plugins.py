from pathlib import Path

import pytest

from app.memory import MemoryProvenance
from app.plugins import PluginIsolation, PluginPermission, PluginStatus, PluginStore


def test_plugin_lifecycle_is_declarative_versioned_and_restart_safe(tmp_path: Path):
    store = PluginStore(tmp_path / "plugins.jsonl")
    provenance = MemoryProvenance(source_type="test", verified=True)
    plugin = store.register(
        plugin_id="calendar",
        name="Calendar integration",
        description="Adds read-only calendar tools",
        capabilities=("calendar.read",),
        permissions=(PluginPermission.NETWORK_READ, PluginPermission.TOOL_REGISTER),
        entrypoint="plugin://calendar@1",
        isolation=PluginIsolation.PROCESS,
        test_refs=("test:calendar",),
        provenance=provenance,
    )

    testing = store.transition(plugin.plugin_id, PluginStatus.TESTING, provenance=provenance)
    review = store.transition(plugin.plugin_id, PluginStatus.REVIEW_REQUIRED, provenance=provenance)
    approved = store.transition(plugin.plugin_id, PluginStatus.APPROVED, provenance=provenance)
    active = store.transition(plugin.plugin_id, PluginStatus.ACTIVE, provenance=provenance)
    reopened = PluginStore(store.path).inspect("calendar")

    assert testing.version == 2
    assert review.status is PluginStatus.REVIEW_REQUIRED
    assert approved.status is PluginStatus.APPROVED
    assert active.status is PluginStatus.ACTIVE
    assert reopened.current == active
    assert len(reopened.history) == 5
    assert not hasattr(reopened.current, "callable")


def test_plugin_activation_requires_tests_approval_isolation_and_rollback(tmp_path: Path):
    store = PluginStore(tmp_path / "plugins.jsonl")
    provenance = MemoryProvenance(source_type="test")
    plugin = store.register(
        plugin_id="unsafe",
        name="Unsafe plugin",
        description="No isolation",
        capabilities=("demo",),
        entrypoint="plugin://unsafe@1",
        isolation=PluginIsolation.NONE,
        provenance=provenance,
    )

    with pytest.raises(ValueError, match="test references"):
        store.transition(plugin.plugin_id, PluginStatus.TESTING, provenance=provenance)

    tested = store.revise(
        plugin.plugin_id,
        test_refs=("test:unsafe",),
        provenance=provenance,
    )
    store.transition(tested.plugin_id, PluginStatus.TESTING, provenance=provenance)
    store.transition(tested.plugin_id, PluginStatus.REVIEW_REQUIRED, provenance=provenance)
    with pytest.raises(ValueError, match="isolation"):
        store.transition(tested.plugin_id, PluginStatus.APPROVED, provenance=provenance)

    safe = store.revise(
        tested.plugin_id,
        isolation=PluginIsolation.CONTAINER,
        provenance=provenance,
    )
    store.transition(safe.plugin_id, PluginStatus.TESTING, provenance=provenance)
    store.transition(safe.plugin_id, PluginStatus.REVIEW_REQUIRED, provenance=provenance)
    store.transition(safe.plugin_id, PluginStatus.APPROVED, provenance=provenance)
    active = store.transition(safe.plugin_id, PluginStatus.ACTIVE, provenance=provenance)
    rolled_back = store.rollback(active.plugin_id, 1, provenance=provenance)

    assert rolled_back.status is PluginStatus.ROLLBACK
    assert rolled_back.entrypoint == "plugin://unsafe@1"
    assert rolled_back.version == active.version + 1


def test_plugin_manifest_rejects_filesystem_entrypoints(tmp_path: Path):
    store = PluginStore(tmp_path / "plugins.jsonl")

    with pytest.raises(ValueError, match="logical reference"):
        store.register(
            plugin_id="path",
            name="Path plugin",
            description="Invalid entrypoint",
            capabilities=("demo",),
            entrypoint="C:\\plugin.py",
            provenance=MemoryProvenance(source_type="test"),
        )
