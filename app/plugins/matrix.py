"""Deterministic batch compatibility reporting for plugin manifests."""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field

from .models import PluginRevision
from .sdk import (
    PluginCompatibilityFinding,
    PluginCompatibilityPolicy,
    PluginFindingSeverity,
)


class PluginMatrixEntry(BaseModel):
    """Compatibility result for one immutable manifest revision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plugin_id: str = Field(min_length=1)
    revision_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    compatible: bool
    findings: tuple[PluginCompatibilityFinding, ...] = ()


class PluginCompatibilityMatrixReport(BaseModel):
    """Stable aggregate report for a set of manifests."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    compatible: bool
    entries: tuple[PluginMatrixEntry, ...] = ()
    findings: tuple[PluginCompatibilityFinding, ...] = ()


class PluginCompatibilityMatrix:
    """Check manifests in a deterministic, non-executing batch."""

    def __init__(self, policy: PluginCompatibilityPolicy) -> None:
        self.policy = policy

    def check(self, plugins: Iterable[PluginRevision]) -> PluginCompatibilityMatrixReport:
        ordered = sorted(plugins, key=lambda item: (item.plugin_id, item.version, item.revision_id))
        entries: list[PluginMatrixEntry] = []
        findings: list[PluginCompatibilityFinding] = []
        seen_revisions: set[str] = set()
        for plugin in ordered:
            compatibility = self.policy.check(plugin)
            entry_findings = list(compatibility.findings)
            if plugin.revision_id in seen_revisions:
                entry_findings.append(
                    PluginCompatibilityFinding(
                        code="duplicate_revision",
                        severity=PluginFindingSeverity.ERROR,
                        message="plugin revision identity appears more than once",
                    )
                )
            seen_revisions.add(plugin.revision_id)
            entry = PluginMatrixEntry(
                plugin_id=plugin.plugin_id,
                revision_id=plugin.revision_id,
                version=plugin.version,
                compatible=not any(
                    item.severity is PluginFindingSeverity.ERROR for item in entry_findings
                ),
                findings=tuple(entry_findings),
            )
            entries.append(entry)
            findings.extend(entry_findings)
        return PluginCompatibilityMatrixReport(
            compatible=not any(item.severity is PluginFindingSeverity.ERROR for item in findings),
            entries=tuple(entries),
            findings=tuple(findings),
        )
