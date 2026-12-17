import pytest

from app.api import ApiConfig, ExposureSeverity, validate_api_exposure


def test_local_single_user_profile_is_supported_without_findings():
    report = validate_api_exposure(ApiConfig())

    assert report.profile == "local_single_user"
    assert report.supported
    assert report.findings == ()


def test_reverse_proxy_requires_bearer_and_external_transport_controls():
    without_auth = validate_api_exposure(ApiConfig(), reverse_proxy=True)
    with_auth = validate_api_exposure(ApiConfig(bearer_token="proxy-secret"), reverse_proxy=True)

    assert not without_auth.supported
    assert any(item.code == "proxy_auth_required" for item in without_auth.findings)
    assert with_auth.supported
    assert any(
        item.severity is ExposureSeverity.WARNING
        and item.code == "proxy_transport_controls_external"
        for item in with_auth.findings
    )


def test_multi_user_and_public_network_profiles_fail_closed():
    multi_user = validate_api_exposure(ApiConfig(bearer_token="secret"), multi_user=True)
    public = validate_api_exposure(ApiConfig(bearer_token="secret"), public_network=True)

    assert not multi_user.supported
    assert any(item.code == "multi_user_unsupported" for item in multi_user.findings)
    assert not public.supported
    assert any(item.code == "public_network_unsupported" for item in public.findings)


def test_api_config_still_rejects_non_loopback_hosts():
    with pytest.raises(ValueError, match="loopback"):
        ApiConfig(host="192.0.2.10", bearer_token="secret")
