"""Evidence-based, model-independent learning foundation."""

from .models import (
    LearningEvidence,
    LearningFeedback,
    LearningMetrics,
    OutcomeLabel,
    RegressionReport,
)
from .promotion import LearnedProcedureManager, PromotionDecision
from .store import LearningStore, evidence_from_mapping
from .strategy import (
    ProposalStatus,
    StrategyAdvisor,
    StrategyArea,
    StrategyProposal,
    strategy_for,
)

__all__ = [
    "LearnedProcedureManager",
    "LearningEvidence",
    "LearningFeedback",
    "LearningMetrics",
    "LearningStore",
    "OutcomeLabel",
    "PromotionDecision",
    "ProposalStatus",
    "RegressionReport",
    "StrategyAdvisor",
    "StrategyArea",
    "StrategyProposal",
    "evidence_from_mapping",
    "strategy_for",
]
