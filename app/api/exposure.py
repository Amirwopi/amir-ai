"""Deployment exposure validation for the local API boundary."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from .models import ApiConfig


class ExposureSeverity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class ExposureFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1)
    severity: ExposureSeverity
    message: str = Field(min_length=1)


class ExposureReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    profile: str = Field(min_length=1)
    supported: bool
    findings: tuple[ExposureFinding, ...] = ()


def validate_api_exposure(
    config: ApiConfig,
    *,
    reverse_proxy: bool = False,
    multi_user: bool = False,
    public_network: bool = False,
) -> ExposureReport:
    """Validate deployment assumptions without opening a network listener.

    The application supports a local single-user loopback profile. A reverse
    proxy is only conditionally supported when bearer authentication is set;
    TLS, origin, and CSRF controls remain proxy responsibilities. Multi-user or
    public-network deployment is rejected rather than inferred from local auth.
    """
    findings: list[ExposureFinding] = []
    profile = "local_single_user"
    if reverse_proxy:
        profile = "reverse_proxy"
        if config.bearer_token is None:
            findings.append(
                ExposureFinding(
                    code="proxy_auth_required",
                    severity=ExposureSeverity.ERROR,
                    message="reverse-proxy exposure requires a bearer token",
                )
            )
        findings.append(
            ExposureFinding(
                code="proxy_transport_controls_external",
                severity=ExposureSeverity.WARNING,
                message="TLS, origin, and CSRF controls must be enforced by the reverse proxy",
            )
        )
    if multi_user:
        profile = "multi_user"
        findings.append(
            ExposureFinding(
                code="multi_user_unsupported",
                severity=ExposureSeverity.ERROR,
                message="multi-user authorization and data isolation are not implemented",
            )
        )
    if public_network:
        profile = "public_network"
        findings.append(
            ExposureFinding(
                code="public_network_unsupported",
                severity=ExposureSeverity.ERROR,
                message="public-network exposure is unsupported; the API is loopback-only",
            )
        )
    return ExposureReport(
        profile=profile,
        supported=not any(item.severity is ExposureSeverity.ERROR for item in findings),
        findings=tuple(findings),
    )
