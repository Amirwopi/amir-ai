"""Application-owned plugin manifest and lifecycle contracts."""

from .bundle import (
    PluginBundleArchiveReport,
    PluginBundlePublisher,
    PluginBundleReport,
    PluginBundleTemplate,
    PluginBundleValidator,
)
from .integration import PluginIntegrationPolicy, PluginIntegrationStatus, PluginToolGrant
from .matrix import PluginCompatibilityMatrix, PluginCompatibilityMatrixReport, PluginMatrixEntry
from .models import (
    PluginInspection,
    PluginIsolation,
    PluginPermission,
    PluginRevision,
    PluginStatus,
)
from .registry import PluginRegistry
from .sdk import (
    PluginCompatibilityFinding,
    PluginCompatibilityPolicy,
    PluginCompatibilityReport,
    PluginHostContract,
    PluginTemplate,
    PluginTestHarness,
    PluginTestReport,
)
from .store import PluginStore

__all__ = [
    "PluginRegistry",
    "PluginBundleArchiveReport",
    "PluginBundlePublisher",
    "PluginBundleReport",
    "PluginBundleTemplate",
    "PluginBundleValidator",
    "PluginIntegrationPolicy",
    "PluginIntegrationStatus",
    "PluginToolGrant",
    "PluginCompatibilityMatrix",
    "PluginCompatibilityMatrixReport",
    "PluginMatrixEntry",
    "PluginInspection",
    "PluginIsolation",
    "PluginPermission",
    "PluginRevision",
    "PluginStatus",
    "PluginCompatibilityFinding",
    "PluginCompatibilityPolicy",
    "PluginCompatibilityReport",
    "PluginHostContract",
    "PluginTemplate",
    "PluginTestHarness",
    "PluginTestReport",
    "PluginStore",
]
