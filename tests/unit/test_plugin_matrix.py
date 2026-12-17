from app.plugins import (
    PluginCompatibilityMatrix,
    PluginCompatibilityPolicy,
    PluginHostContract,
    PluginIsolation,
    PluginPermission,
    PluginTemplate,
)


def _plugin(plugin_id: str, *, version: int = 1, entrypoint: str | None = None):
    plugin = PluginTemplate.draft(
        plugin_id=plugin_id,
        name=plugin_id.title(),
        description="Test extension",
        capability="calendar.read",
        entrypoint=entrypoint or f"plugin://{plugin_id}@{version}",
        permissions=(PluginPermission.NETWORK_READ,),
        test_ref=f"test:{plugin_id}",
        isolation=PluginIsolation.PROCESS,
    )
    return plugin.model_copy(update={"version": version})


def test_compatibility_matrix_is_sorted_and_does_not_load_entrypoints():
    contract = PluginHostContract(
        capabilities=frozenset({"calendar.read"}),
        permissions=frozenset({PluginPermission.NETWORK_READ}),
    )
    plugins = [_plugin("zeta"), _plugin("alpha", version=2), _plugin("alpha")]

    report = PluginCompatibilityMatrix(PluginCompatibilityPolicy(contract)).check(plugins)

    assert report.compatible
    assert [(entry.plugin_id, entry.version) for entry in report.entries] == [
        ("alpha", 1),
        ("alpha", 2),
        ("zeta", 1),
    ]
    assert report.findings == ()
    assert all("entrypoint" not in entry.model_dump() for entry in report.entries)


def test_compatibility_matrix_rejects_duplicate_revision_identity():
    plugin = _plugin("duplicate")
    duplicate = plugin.model_copy()
    contract = PluginHostContract(
        capabilities=frozenset({"calendar.read"}),
        permissions=frozenset({PluginPermission.NETWORK_READ}),
    )

    report = PluginCompatibilityMatrix(PluginCompatibilityPolicy(contract)).check(
        [plugin, duplicate]
    )

    assert not report.compatible
    assert any(item.code == "duplicate_revision" for item in report.findings)
