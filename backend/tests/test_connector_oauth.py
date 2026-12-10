from app.services import connectors


def test_oauth_catalog_has_supported_provider_configuration():
    providers = {item["provider"] for item in connectors.list_catalog()}
    assert providers == set(connectors.OAUTH)
    assert {"google_drive", "gmail", "google_calendar", "microsoft_365", "slack", "notion", "hubspot", "github", "linkedin"} <= providers


def test_oauth_state_is_hashed_and_not_reversible():
    raw = "random-one-time-oauth-state"
    hashed = connectors.hash_oauth_state(raw)
    assert hashed != raw
    assert hashed == connectors.hash_oauth_state(raw)
    assert len(hashed) == 64


def test_provider_callbacks_use_https_redirect_uri(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(
        connector_oauth_redirect_base_url="https://api.example.test"
    ))
    for provider in connectors.OAUTH:
        assert connectors._redirect_uri(provider).startswith("https://api.example.test/api/v1/connectors/oauth/")


def test_linkedin_uses_current_openid_connect_scopes_and_profile_endpoint():
    config = connectors.OAUTH["linkedin"]
    assert config["authorize"] == "https://www.linkedin.com/oauth/v2/authorization"
    assert config["token"] == "https://www.linkedin.com/oauth/v2/accessToken"
    assert config["scopes"] == ["openid", "profile", "email"]
    catalog = {item["provider"]: item for item in connectors.list_catalog()}
    assert catalog["linkedin"]["actions"] == ["profile"]



def test_github_requests_repository_and_workflow_permissions():
    config = connectors.OAUTH["github"]
    assert config["scopes"] == ["read:user", "read:org", "repo", "workflow"]


def test_github_catalog_explains_oauth_setup_and_scope_risk(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(
        github_client_id=None,
        github_client_secret=None,
        google_client_id=None,
        google_client_secret=None,
        connector_oauth_redirect_base_url="https://harmonia-api-r502.onrender.com",
    ))
    item = next(item for item in connectors.list_catalog() if item["provider"] == "github")
    assert item["configured"] is False
    assert "GITHUB_CLIENT_ID" in item["setup_note"]
    assert "repo" in item["setup_note"]
    assert "GitHub App" in item["setup_note"]
