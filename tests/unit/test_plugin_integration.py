from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.plugins import (
    PluginCompatibilityPolicy,
    PluginHostContract,
    PluginIntegrationPolicy,
    PluginIntegrationStatus,
    PluginIsolation,
    PluginPermission,
    PluginRevision,
    PluginStatus,
    PluginTemplate,
)
from app.tools import ToolPermission, ToolRisk
from app.tools.contracts import ToolContract


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")


def descriptor(*, permission: ToolPermission = ToolPermission.FILESYSTEM_READ):
    return ToolContract(
        name="filesystem.read",
        version="1.0.0",
        description="Read bounded files",
        args_model=Args,
        result_model=Result,
        permissions=frozenset({permission}),
        risk=ToolRisk.READ_ONLY,
    ).describe()


def active_plugin(*, permissions=(PluginPermission.FILESYSTEM_READ,)) -> PluginRevision:
    return PluginTemplate.draft(
        plugin_id="reader",
        name="Reader",
        description="Read files",
        capability="filesystem.read",
        entrypoint="plugin://reader@1",
        permissions=permissions,
        test_ref="test:reader",
        isolation=PluginIsolation.PROCESS,
    ).model_copy(update={"status": PluginStatus.ACTIVE})


def policy() -> PluginIntegrationPolicy:
    host = PluginHostContract(
        capabilities=frozenset({"filesystem.read"}),
        permissions=frozenset({PluginPermission.FILESYSTEM_READ}),
        required_permissions={"filesystem.read": frozenset({PluginPermission.FILESYSTEM_READ})},
    )
    return PluginIntegrationPolicy(PluginCompatibilityPolicy(host))


def test_active_plugin_gets_only_declared_canonical_tool_grant(tmp_path: Path):
    del tmp_path
    grant = policy().authorize(active_plugin(), descriptor())

    assert grant.status is PluginIntegrationStatus.GRANTED
    assert grant.granted
    assert grant.permissions == (ToolPermission.FILESYSTEM_READ,)


def test_non_active_or_undeclared_plugin_is_denied_without_execution():
    draft = active_plugin().model_copy(update={"status": PluginStatus.DRAFT})
    missing_permission = active_plugin(permissions=())

    draft_grant = policy().authorize(draft, descriptor())
    denied_grant = policy().authorize(missing_permission, descriptor())

    assert draft_grant.status is PluginIntegrationStatus.DENIED
    assert denied_grant.status is PluginIntegrationStatus.DENIED
    assert not draft_grant.granted
    assert not denied_grant.granted


def test_integration_requires_approval_for_approval_gated_tool():
    tool = descriptor()
    tool = tool.model_copy(update={"requires_approval": True})

    denied = policy().authorize(active_plugin(), tool)
    granted = policy().authorize(active_plugin(), tool, approval_granted=True)

    assert denied.status is PluginIntegrationStatus.DENIED
    assert granted.status is PluginIntegrationStatus.GRANTED
