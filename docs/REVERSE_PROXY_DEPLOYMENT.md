# Reverse Proxy Deployment Runbook

The local API is loopback-only by design (`ApiConfig` rejects non-loopback
hosts). Exposing it through a reverse proxy crosses a trust boundary and is
therefore a reviewed, fail-closed operation. This runbook defines the only
supported exposure profile and how `app/release/proxy_review.py` validates a
declared deployment.

## Supported profile

| Requirement | Value | Checked by |
| --- | --- | --- |
| Upstream binding | `127.0.0.1:<port>` only | `upstream_not_loopback` (blocking) |
| TLS | Terminated at the proxy; plain HTTP never leaves the host | `tls_not_terminated` (blocking) |
| Authentication | Proxy forwards and requires the API bearer token | `bearer_not_required` (blocking) |
| Exposure | Local network at most; public exposure needs the reviewed multi-user profile | `public_exposure_without_multi_user_profile` (blocking) |
| Body limit | At most the transport dispatch cap (1 MiB) | `body_limit_above_api_limit` (warning) |

A deployment whose declared profile contains any blocking finding must not be
started. The checker is report-only: it validates the operator's declaration,
it never configures or starts a proxy.

## Review procedure

1. Declare the deployment facts as a `ProxyDeploymentProfile`.
2. Run `review_proxy_deployment(profile)`; treat `approved=False` as a hard
   stop.
3. Record the review verdict with the deployment change that introduced it.
4. Re-run the review after every change to TLS, auth forwarding, exposure, or
   the upstream binding.

## Public exposure

The application is single-user and local-first. A multi-user public profile is
outside the supported posture; when an operator declares
`public_exposure=True`, the checker requires `multi_user_profile=True` and
marks the result with a permanent re-review warning
(`public_exposure_reviewed`). That warning is not a pass: the deployment
remains outside the local-first support statement and must be re-reviewed
after every change.

## Never do

- Do not bind the upstream API to a non-loopback address "temporarily".
- Do not relax TLS between proxy and client for local-network convenience.
- Do not forward unauthenticated traffic to the API; the proxy must require
  the same bearer credential the API validates.
- Do not treat the `public_exposure_reviewed` warning as an approval to skip
  future reviews.
