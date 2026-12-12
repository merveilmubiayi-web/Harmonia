import httpx

from app.services.connectors import _github_forbidden_detail


def test_github_forbidden_reports_rate_limit_without_exposing_credentials():
    response = httpx.Response(
        403,
        headers={"X-RateLimit-Remaining": "0"},
        json={"message": "API rate limit exceeded"},
    )

    status, detail = _github_forbidden_detail(response, action="la lecture")

    assert status == 429
    assert "quota" in detail.lower()
    assert "token" not in detail.lower()


def test_github_forbidden_reports_organization_sso_requirement():
    response = httpx.Response(
        403,
        headers={"X-GitHub-SSO": "required; url=https://github.com/orgs/example/sso"},
        json={"message": "Resource protected by organization SAML enforcement."},
    )

    status, detail = _github_forbidden_detail(response, action="la lecture")

    assert status == 403
    assert "SSO" in detail
    assert "organisation" in detail


def test_github_forbidden_reports_granted_and_required_oauth_scopes():
    response = httpx.Response(
        403,
        headers={
            "X-OAuth-Scopes": "read:user",
            "X-Accepted-OAuth-Scopes": "repo",
        },
        json={"message": "Requires authentication"},
    )

    status, detail = _github_forbidden_detail(response, action="la lecture")

    assert status == 403
    assert "read:user" in detail
    assert "repo" in detail


def test_github_unauthorized_requests_reconnection():
    response = httpx.Response(401, json={"message": "Bad credentials"})

    status, detail = _github_forbidden_detail(response, action="la lecture")

    assert status == 401
    assert "Reconnectez GitHub" in detail
