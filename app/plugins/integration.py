"""Application-owned authorization for plugin access to canonical tools."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.tools import ToolDescriptor, ToolPermission

from .models import PluginIsolation, PluginPermission, PluginRevision, PluginStatus
from .sdk import PluginCompatibilityPolicy


class PluginIntegrationStatus(StrEnum):
    GRANTED = "granted"
    DENIED = "denied"


class PluginToolGrant(BaseModel):
    """Auditable authorization decision; it contains no callable or entrypoint."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: PluginIntegrationStatus
    plugin_id: str = Field(min_length=1)
    revision_id: str = Field(min_length=1)
    tool_name: str = Field(min_length=1)
    tool_version: str = Field(min_length=1)
    isolation: PluginIsolation
    reason: str = Field(min_length=1)
    permissions: tuple[ToolPermission, ...] = ()

    @property
    def granted(self) -> bool:
        return self.status is PluginIntegrationStatus.GRANTED


_PLUGIN_TO_TOOL_PERMISSION = {
    ToolPermission.FILESYSTEM_READ: PluginPermission.FILESYSTEM_READ,
    ToolPermission.MEMORY_READ: PluginPermission.MEMORY_READ,
}


class PluginIntegrationPolicy:
    """Authorize canonical tool access without loading or executing plugin code."""

    def __init__(self, compatibility: PluginCompatibilityPolicy) -> None:
        self.compatibility = compatibility

    def authorize(
        self,
        plugin: PluginRevision,
        tool: ToolDescriptor,
        *,
        approval_granted: bool = False,
    ) -> PluginToolGrant:
        base = dict(
            plugin_id=plugin.plugin_id,
            revision_id=plugin.revision_id,
            tool_name=tool.name,
            tool_version=tool.version,
            isolation=plugin.isolation,
            permissions=tool.permissions,
        )
        if plugin.status is not PluginStatus.ACTIVE:
            return PluginToolGrant(
                **base,
                status=PluginIntegrationStatus.DENIED,
                reason="plugin must be active before canonical tool access is granted",
            )
        compatibility = self.compatibility.check(plugin)
        if not compatibility.compatible:
            return PluginToolGrant(
                **base,
                status=PluginIntegrationStatus.DENIED,
                reason="plugin is incompatible with the host contract",
            )
        missing = [
            required
            for required in tool.permissions
            if _PLUGIN_TO_TOOL_PERMISSION.get(required) not in plugin.permissions
        ]
        if missing:
            return PluginToolGrant(
                **base,
                status=PluginIntegrationStatus.DENIED,
                reason="plugin has not declared every canonical tool permission",
            )
        if tool.requires_approval and not approval_granted:
            return PluginToolGrant(
                **base,
                status=PluginIntegrationStatus.DENIED,
                reason="canonical tool requires explicit approval",
            )
        return PluginToolGrant(
            **base,
            status=PluginIntegrationStatus.GRANTED,
            reason="active plugin is authorized through the canonical tool contract",
        )
