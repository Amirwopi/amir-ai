"""Report-only deterministic review for reverse-proxy deployments.

Exposing the loopback API behind a reverse proxy crosses a documented trust
boundary (see ``docs/REVERSE_PROXY_DEPLOYMENT.md``). This module makes that
review deterministic: an operator declares the deployment profile as typed
data, and the checker applies the fail-closed requirements from the threat
model — TLS termination, mandatory bearer forwarding, loopback-only upstream
binding, and an explicit multi-user profile before any public exposure. It is
report-only: nothing is configured, started, or changed by this module.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress


class ProxyFindingSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    BLOCKING = "blocking"


class ProxyDeploymentProfile(BaseModel):
    """Operator-declared facts about the reverse-proxy deployment."""

    model_config = ConfigDict(extra="forbid")

    upstream_host: IPvAnyAddress
    upstream_port: int = Field(ge=1, le=65_535)
    tls_terminated: bool = False
    bearer_forwarded: bool = False
    public_exposure: bool = False
    multi_user_profile: bool = False
    request_body_limit_bytes: int = Field(default=1_000_000, ge=1)


class ProxyFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    severity: ProxyFindingSeverity
    message: str


class ProxyDeploymentReview(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    approved: bool
    findings: tuple[ProxyFinding, ...]

    @property
    def blocking(self) -> tuple[ProxyFinding, ...]:
        return tuple(
            item for item in self.findings if item.severity is ProxyFindingSeverity.BLOCKING
        )


def review_proxy_deployment(profile: ProxyDeploymentProfile) -> ProxyDeploymentReview:
    """Apply the documented fail-closed requirements to a declared profile."""

    findings: list[ProxyFinding] = []
    if str(profile.upstream_host) != "127.0.0.1":
        findings.append(
            ProxyFinding(
                code="upstream_not_loopback",
                severity=ProxyFindingSeverity.BLOCKING,
                message="the local API must stay bound to 127.0.0.1 behind the proxy",
            )
        )
    if not profile.tls_terminated:
        findings.append(
            ProxyFinding(
                code="tls_not_terminated",
                severity=ProxyFindingSeverity.BLOCKING,
                message="TLS must terminate at the proxy before any traffic leaves the host",
            )
        )
    if not profile.bearer_forwarded:
        findings.append(
            ProxyFinding(
                code="bearer_not_required",
                severity=ProxyFindingSeverity.BLOCKING,
                message="the proxy must forward and require the API bearer credential",
            )
        )
    if profile.public_exposure and not profile.multi_user_profile:
        findings.append(
            ProxyFinding(
                code="public_exposure_without_multi_user_profile",
                severity=ProxyFindingSeverity.BLOCKING,
                message=(
                    "public exposure requires the reviewed multi-user profile; "
                    "the local API is single-user by design"
                ),
            )
        )
    if profile.public_exposure and profile.multi_user_profile:
        findings.append(
            ProxyFinding(
                code="public_exposure_reviewed",
                severity=ProxyFindingSeverity.WARNING,
                message=(
                    "multi-user public exposure is reviewed but remains outside the "
                    "supported local-first profile; re-review after every change"
                ),
            )
        )
    if profile.request_body_limit_bytes > 1_000_000:
        findings.append(
            ProxyFinding(
                code="body_limit_above_api_limit",
                severity=ProxyFindingSeverity.WARNING,
                message="proxy body limit exceeds the transport's 1 MiB dispatch cap",
            )
        )
    if not findings:
        findings.append(
            ProxyFinding(
                code="profile_matches_documented_runbook",
                severity=ProxyFindingSeverity.INFO,
                message="declared profile matches the reverse-proxy deployment runbook",
            )
        )
    return ProxyDeploymentReview(
        approved=not any(item.severity is ProxyFindingSeverity.BLOCKING for item in findings),
        findings=tuple(findings),
    )


__all__ = [
    "ProxyDeploymentProfile",
    "ProxyDeploymentReview",
    "ProxyFinding",
    "ProxyFindingSeverity",
    "review_proxy_deployment",
]
