"""Evidence-based, model-independent learning foundation."""

from .application import (
    ActivationStatus,
    StrategyActivation,
    StrategyApplier,
    StrategyNotApprovedError,
    StrategyRegistration,
    UnknownStrategyError,
)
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
    "ActivationStatus",
    "LearnedProcedureManager",
    "LearningEvidence",
    "LearningFeedback",
    "LearningMetrics",
    "LearningStore",
    "OutcomeLabel",
    "PromotionDecision",
    "ProposalStatus",
    "RegressionReport",
    "StrategyActivation",
    "StrategyAdvisor",
    "StrategyApplier",
    "StrategyArea",
    "StrategyNotApprovedError",
    "StrategyProposal",
    "StrategyRegistration",
    "UnknownStrategyError",
    "evidence_from_mapping",
    "strategy_for",
]
