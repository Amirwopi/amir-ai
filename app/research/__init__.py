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
from .web import (
    BoundedWebResearchAdapter,
    HttpxWebFetchTransport,
    WebFetchLimits,
    WebFetchResponse,
    WebFetchTransport,
    extract_page_text,
)

__all__ = [
    "BoundedWebResearchAdapter",
    "ClaimConflict",
    "ClaimReviewStatus",
    "ContentTrust",
    "HttpxWebFetchTransport",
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
    "WebFetchLimits",
    "WebFetchResponse",
    "WebFetchTransport",
    "extract_page_text",
]
