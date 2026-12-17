"""Pure autonomy policy evaluator and global pause control."""

from __future__ import annotations

import threading

from .models import (
    AutonomyDecision,
    AutonomyLevel,
    AutonomyPolicy,
    AutonomyRequest,
)


class GlobalPause:
    def __init__(self) -> None:
        self._event = threading.Event()

    def pause(self) -> None:
        self._event.set()

    def resume(self) -> None:
        self._event.clear()

    @property
    def active(self) -> bool:
        return self._event.is_set()


class AutonomyEvaluator:
    """Evaluate authorization; this class has no execution capability."""

    def __init__(self, policy: AutonomyPolicy | None = None, pause: GlobalPause | None = None):
        self.policy = policy or AutonomyPolicy()
        self.pause = pause or GlobalPause()

    def evaluate(self, request: AutonomyRequest) -> AutonomyDecision:
        if self.pause.active or self.policy.global_pause:
            return self._deny(request, "global pause is active", escalated=True)
        if request.action in self.policy.prohibited_actions:
            return self._deny(request, "action is prohibited", escalated=True)
        if self.policy.level is AutonomyLevel.OBSERVE:
            return self._deny(request, "observe level cannot execute actions")
        if self.policy.level is AutonomyLevel.SUGGEST:
            return self._deny(request, "suggest level cannot execute actions")
        if request.action in self.policy.approval_required_for and not request.approval_granted:
            return AutonomyDecision(
                allowed=False,
                requires_approval=True,
                escalated=True,
                reason="explicit approval is required",
                policy_level=self.policy.level,
            )
        if self.policy.level is AutonomyLevel.APPROVAL_REQUIRED and not request.approval_granted:
            return AutonomyDecision(
                allowed=False,
                requires_approval=True,
                escalated=True,
                reason="autonomy level requires explicit approval",
                policy_level=self.policy.level,
            )
        return AutonomyDecision(
            allowed=self.policy.level is AutonomyLevel.BOUNDED_EXECUTE,
            reason="bounded action permitted by policy",
            policy_level=self.policy.level,
        )

    def _deny(self, request: AutonomyRequest, reason: str, *, escalated: bool = False):
        del request
        return AutonomyDecision(
            allowed=False,
            escalated=escalated,
            reason=reason,
            policy_level=self.policy.level,
        )
