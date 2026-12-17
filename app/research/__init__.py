"""Provider-neutral research storage and trust-boundary contracts."""

from .local import LocalResearchAdapter, LocalSearchLimits
from .models import (
    ContentTrust,
    ResearchCitation,
    ResearchEvidence,
    ResearchObjective,
    ResearchRun,
    ResearchSource,
    ResearchStatus,
    SourceTrust,
)
from .store import ResearchStore
from .summary import (
    ClaimConflict,
    ClaimReviewStatus,
    ResearchClaim,
    ResearchSummarizer,
    ResearchSummary,
)

__all__ = [
    "ClaimConflict",
    "ClaimReviewStatus",
    "ContentTrust",
    "LocalResearchAdapter",
    "LocalSearchLimits",
    "ResearchCitation",
    "ResearchEvidence",
    "ResearchObjective",
    "ResearchRun",
    "ResearchSource",
    "ResearchStatus",
    "ResearchClaim",
    "ResearchSummarizer",
    "ResearchSummary",
    "ResearchStore",
    "SourceTrust",
]
