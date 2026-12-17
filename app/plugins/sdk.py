"""Developer-facing plugin templates, compatibility checks, and test harness."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.memory import MemoryProvenance

from .models import PluginIsolation, PluginPermission, PluginRevision, PluginStatus


class PluginFindingSeverity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class PluginCompatibilityFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1)
    severity: PluginFindingSeverity
    message: str = Field(min_length=1)


class PluginCompatibilityReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    compatible: bool
    findings: tuple[PluginCompatibilityFinding, ...] = ()


class PluginHostContract(BaseModel):
    """Capabilities and permissions a host explicitly offers to extensions."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    manifest_version: int = Field(default=1, ge=1)
    capabilities: frozenset[str] = frozenset()
    permissions: frozenset[PluginPermission] = frozenset()
    isolations: frozenset[PluginIsolation] = frozenset(
        {PluginIsolation.PROCESS, PluginIsolation.CONTAINER}
    )
    required_permissions: Mapping[str, frozenset[PluginPermission]] = {}


class PluginCompatibilityPolicy:
    """Validate a manifest against an application-owned host contract."""

    def __init__(self, contract: PluginHostContract) -> None:
        self.contract = contract

    def check(self, plugin: PluginRevision) -> PluginCompatibilityReport:
        findings: list[PluginCompatibilityFinding] = []
        if plugin.manifest_version > self.contract.manifest_version:
            findings.append(
                PluginCompatibilityFinding(
                    code="manifest_version_unsupported",
                    severity=PluginFindingSeverity.ERROR,
                    message="plugin manifest version is newer than the host contract",
                )
            )
        unknown_capabilities = set(plugin.capabilities) - set(self.contract.capabilities)
        if unknown_capabilities:
            findings.append(
                PluginCompatibilityFinding(
                    code="capability_unavailable",
                    severity=PluginFindingSeverity.ERROR,
                    message=f"host does not offer: {', '.join(sorted(unknown_capabilities))}",
                )
            )
        denied_permissions = set(plugin.permissions) - set(self.contract.permissions)
        if denied_permissions:
            findings.append(
                PluginCompatibilityFinding(
                    code="permission_unavailable",
                    severity=PluginFindingSeverity.ERROR,
                    message=(
                        "host denies: "
                        + ", ".join(sorted(item.value for item in denied_permissions))
                    ),
                )
            )
        missing_required = {
            permission
            for capability in plugin.capabilities
            for permission in self.contract.required_permissions.get(capability, frozenset())
            if permission not in plugin.permissions
        }
        if missing_required:
            findings.append(
                PluginCompatibilityFinding(
                    code="permission_undeclared",
                    severity=PluginFindingSeverity.ERROR,
                    message=(
                        "plugin does not declare required permissions: "
                        + ", ".join(sorted(item.value for item in missing_required))
                    ),
                )
            )
        if plugin.isolation not in self.contract.isolations:
            findings.append(
                PluginCompatibilityFinding(
                    code="isolation_unsupported",
                    severity=PluginFindingSeverity.ERROR,
                    message=f"host does not support {plugin.isolation.value} isolation",
                )
            )
        if not plugin.test_refs:
            findings.append(
                PluginCompatibilityFinding(
                    code="tests_missing",
                    severity=PluginFindingSeverity.WARNING,
                    message="plugin has no extension test references",
                )
            )
        return PluginCompatibilityReport(
            compatible=not any(
                finding.severity is PluginFindingSeverity.ERROR for finding in findings
            ),
            findings=tuple(findings),
        )


class PluginTestReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    checks: tuple[str, ...] = ()
    findings: tuple[PluginCompatibilityFinding, ...] = ()


class PluginTestHarness:
    """Run deterministic manifest checks without importing or executing a plugin."""

    def __init__(self, policy: PluginCompatibilityPolicy) -> None:
        self.policy = policy

    def run(self, plugin: PluginRevision) -> PluginTestReport:
        compatibility = self.policy.check(plugin)
        findings = list(compatibility.findings)
        checks = ["manifest_schema", "compatibility", "entrypoint_not_loaded"]
        if plugin.status is not PluginStatus.DRAFT:
            findings.append(
                PluginCompatibilityFinding(
                    code="test_requires_draft",
                    severity=PluginFindingSeverity.ERROR,
                    message="extension harness accepts only draft manifests",
                )
            )
        if plugin.isolation is PluginIsolation.NONE:
            findings.append(
                PluginCompatibilityFinding(
                    code="isolation_required",
                    severity=PluginFindingSeverity.ERROR,
                    message="extension tests require an isolated plugin boundary",
                )
            )
        passed = not any(finding.severity is PluginFindingSeverity.ERROR for finding in findings)
        return PluginTestReport(passed=passed, checks=tuple(checks), findings=tuple(findings))


class PluginTemplate:
    """Small SDK template for creating a draft, never-active manifest."""

    @staticmethod
    def draft(
        *,
        plugin_id: str,
        name: str,
        description: str,
        capability: str,
        entrypoint: str,
        permissions: Iterable[PluginPermission] = (),
        test_ref: str,
        isolation: PluginIsolation = PluginIsolation.PROCESS,
        metadata: Mapping[str, Any] | None = None,
    ) -> PluginRevision:
        return PluginRevision(
            plugin_id=plugin_id,
            version=1,
            name=name,
            description=description,
            capabilities=(capability,),
            permissions=tuple(permissions),
            entrypoint=entrypoint,
            test_refs=(test_ref,),
            isolation=isolation,
            provenance=MemoryProvenance(source_type="plugin_sdk_template"),
            status=PluginStatus.DRAFT,
            metadata=dict(metadata or {}),
        )
