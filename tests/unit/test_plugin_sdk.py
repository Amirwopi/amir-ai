from app.plugins import (
    PluginCompatibilityPolicy,
    PluginHostContract,
    PluginIsolation,
    PluginPermission,
    PluginStatus,
    PluginTemplate,
    PluginTestHarness,
)


def test_plugin_template_and_harness_validate_without_loading_entrypoint():
    plugin = PluginTemplate.draft(
        plugin_id="calendar",
        name="Calendar",
        description="Read calendar data",
        capability="calendar.read",
        entrypoint="plugin://calendar@1",
        permissions=(PluginPermission.NETWORK_READ,),
        test_ref="test:calendar",
    )
    contract = PluginHostContract(
        capabilities=frozenset({"calendar.read"}),
        permissions=frozenset({PluginPermission.NETWORK_READ}),
        required_permissions={"calendar.read": frozenset({PluginPermission.NETWORK_READ})},
    )

    report = PluginTestHarness(PluginCompatibilityPolicy(contract)).run(plugin)

    assert report.passed
    assert "entrypoint_not_loaded" in report.checks


def test_plugin_compatibility_rejects_undeclared_capability_permission_and_isolation():
    plugin = PluginTemplate.draft(
        plugin_id="writer",
        name="Writer",
        description="Write data",
        capability="memory.write",
        entrypoint="plugin://writer@1",
        permissions=(PluginPermission.MEMORY_WRITE,),
        test_ref="test:writer",
        isolation=PluginIsolation.CONTAINER,
    )
    contract = PluginHostContract(
        capabilities=frozenset({"memory.read"}),
        permissions=frozenset({PluginPermission.MEMORY_READ}),
        isolations=frozenset({PluginIsolation.PROCESS}),
    )

    report = PluginCompatibilityPolicy(contract).check(plugin)

    assert not report.compatible
    assert {item.code for item in report.findings} == {
        "capability_unavailable",
        "permission_unavailable",
        "isolation_unsupported",
    }


def test_plugin_harness_rejects_active_or_unisolated_manifest():
    plugin = PluginTemplate.draft(
        plugin_id="unsafe",
        name="Unsafe",
        description="Unsafe extension",
        capability="demo",
        entrypoint="plugin://unsafe@1",
        test_ref="test:unsafe",
        isolation=PluginIsolation.NONE,
    ).model_copy(update={"status": PluginStatus.ACTIVE})
    contract = PluginHostContract(capabilities=frozenset({"demo"}))

    report = PluginTestHarness(PluginCompatibilityPolicy(contract)).run(plugin)

    assert not report.passed
    assert {item.code for item in report.findings} == {
        "test_requires_draft",
        "isolation_unsupported",
        "isolation_required",
    }
