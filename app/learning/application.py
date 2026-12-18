"""Applying approved strategy proposals to the live application runtime.

``StrategyAdvisor`` stops at an approved proposal. This module closes the loop:
after a named reviewer approves a proposal, the owning application registers
its real runtime strategies here and an approved proposal activates exactly one
of them. Every application is fail-closed — an unknown candidate strategy, a
non-approved proposal, or a failing activation callback changes nothing and is
recorded — and every accepted activation is durable, audited, idempotent, and
restorable after restart. Rollback reactivates the baseline through the same
audited path. No neural weights are touched anywhere.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from app.persistence import EventStore, JsonlRecordStore

from .strategy import ProposalStatus, StrategyAdvisor, StrategyArea

STRATEGY_APPLIED_EVENT = "learning.strategy_applied"
STRATEGY_ROLLBACK_EVENT = "learning.strategy_rolled_back"
STRATEGY_FAILED_EVENT = "learning.strategy_application_failed"


class ActivationStatus(StrEnum):
    ACTIVE = "active"
    ROLLED_BACK = "rolled_back"


class StrategyRegistration(BaseModel):
    """One named, application-owned runtime strategy in a reviewable area."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    area: StrategyArea
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=2_000)
    #: Called when the strategy becomes active. Must be idempotent and must
    #: raise on failure; a raise aborts the application before any record is
    #: written, leaving the runtime untouched.
    on_activate: Callable[[], None]


class StrategyActivation(BaseModel):
    """One immutable activation (or rollback) record; latest per area wins."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    proposal_id: str = Field(min_length=1)
    area: StrategyArea
    from_strategy: str = Field(min_length=1, max_length=256)
    to_strategy: str = Field(min_length=1, max_length=256)
    reviewer: str = Field(min_length=1, max_length=128)
    status: ActivationStatus = ActivationStatus.ACTIVE
    applied_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class UnknownStrategyError(KeyError):
    """The proposal's candidate strategy is not registered in the runtime."""


class StrategyNotApprovedError(ValueError):
    """The proposal has not been approved by a named reviewer."""


class StrategyApplier:
    """Activate application-owned strategies from approved proposals, fail-closed."""

    def __init__(self, events: EventStore, path: Path) -> None:
        self._events = events
        self._records = JsonlRecordStore(path, StrategyActivation)
        self._registry: dict[tuple[StrategyArea, str], StrategyRegistration] = {}

    @property
    def path(self) -> Path:
        return self._records.path

    def register(self, registration: StrategyRegistration) -> None:
        key = (registration.area, registration.name)
        if key in self._registry:
            raise ValueError(
                f"strategy already registered: {registration.area}/{registration.name}"
            )
        self._registry[key] = registration

    def registered(self, area: StrategyArea) -> list[str]:
        return sorted(name for (known_area, name) in self._registry if known_area is area)

    def activations(self) -> list[StrategyActivation]:
        return self._records.list_records()

    def active(self, area: StrategyArea) -> StrategyActivation | None:
        """Latest activation record for an area, restored from durable records."""

        current: StrategyActivation | None = None
        for record in self._records.list_records():
            if record.area is area:
                current = record
        if current is not None and current.status is ActivationStatus.ACTIVE:
            return current
        return None

    def apply_approved(
        self,
        advisor: StrategyAdvisor,
        proposal_id: str,
        *,
        applier_identity: str,
    ) -> StrategyActivation:
        """Activate the approved candidate strategy exactly once per proposal."""

        proposal = advisor.current().get(proposal_id)
        if proposal is None:
            raise KeyError(f"unknown proposal ID: {proposal_id}")
        if proposal.status is not ProposalStatus.APPROVED:
            raise StrategyNotApprovedError(
                f"proposal {proposal_id} is {proposal.status.value}, not approved"
            )
        registration = self._registry.get((proposal.area, proposal.candidate_strategy))
        if registration is None:
            raise UnknownStrategyError(
                f"candidate strategy {proposal.area.value}/{proposal.candidate_strategy} "
                "is not registered in the runtime"
            )
        with self._records.exclusive():
            for record in self._records.list_records():
                if record.proposal_id == proposal_id:
                    return record  # idempotent replay
            prior = self.active(proposal.area)
            try:
                registration.on_activate()
            except Exception as exc:
                self._events.append_event(
                    event_type=STRATEGY_FAILED_EVENT,
                    payload={
                        "proposal_id": proposal.proposal_id,
                        "area": proposal.area.value,
                        "candidate_strategy": proposal.candidate_strategy,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                raise
            activation = self._records.append_unlocked(
                StrategyActivation(
                    proposal_id=proposal.proposal_id,
                    area=proposal.area,
                    from_strategy=prior.to_strategy if prior else proposal.baseline_strategy,
                    to_strategy=proposal.candidate_strategy,
                    reviewer=self._reviewer(proposal, applier_identity),
                )
            )
            self._events.append_event(
                event_type=STRATEGY_APPLIED_EVENT,
                payload={
                    "proposal_id": proposal.proposal_id,
                    "area": proposal.area.value,
                    "from_strategy": activation.from_strategy,
                    "to_strategy": activation.to_strategy,
                    "reviewer": activation.reviewer,
                    "activation_id": activation.record_id,
                },
            )
            return activation

    def rollback(
        self,
        area: StrategyArea,
        *,
        baseline_strategy: str,
        reviewer: str,
        proposal_id: str | None = None,
    ) -> StrategyActivation:
        """Reactivate a registered baseline strategy through the audited path."""

        if not reviewer.strip():
            raise ValueError("rollback requires a named reviewer")
        registration = self._registry.get((area, baseline_strategy))
        if registration is None:
            raise UnknownStrategyError(
                f"baseline strategy {area.value}/{baseline_strategy} is not registered"
            )
        prior = self.active(area)
        if prior is None:
            raise ValueError(f"no active strategy to roll back for area {area.value}")
        with self._records.exclusive():
            try:
                registration.on_activate()
            except Exception as exc:
                self._events.append_event(
                    event_type=STRATEGY_FAILED_EVENT,
                    payload={
                        "proposal_id": prior.proposal_id,
                        "area": area.value,
                        "candidate_strategy": baseline_strategy,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                raise
            activation = self._records.append_unlocked(
                StrategyActivation(
                    proposal_id=proposal_id or prior.proposal_id,
                    area=area,
                    from_strategy=prior.to_strategy,
                    to_strategy=baseline_strategy,
                    reviewer=reviewer.strip(),
                    status=ActivationStatus.ROLLED_BACK,
                )
            )
            self._events.append_event(
                event_type=STRATEGY_ROLLBACK_EVENT,
                payload={
                    "proposal_id": activation.proposal_id,
                    "area": area.value,
                    "from_strategy": activation.from_strategy,
                    "to_strategy": activation.to_strategy,
                    "reviewer": activation.reviewer,
                    "activation_id": activation.record_id,
                },
            )
            return activation

    @staticmethod
    def _reviewer(proposal, applier_identity: str) -> str:
        identity = (applier_identity or "").strip()
        if identity:
            return identity
        return proposal.reviewer or "unknown"
