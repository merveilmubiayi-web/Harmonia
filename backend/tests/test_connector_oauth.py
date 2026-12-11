import asyncio

import pytest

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
    catalog = {item["provider"]: item for item in connectors.CONNECTORS}
    assert catalog["github"]["actions"] == ["search", "read", "write"]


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


def test_workspace_repo_validation_accepts_single_character_owner():
    connectors._validate_github_repo("x", "Harmonia")


def test_workspace_rejects_path_traversal_before_calling_github(monkeypatch):
    from fastapi import HTTPException
    from uuid import uuid4
    from types import SimpleNamespace

    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "never-used")
    with pytest.raises(HTTPException) as error:
        connectors.list_github_repository_files(
            SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4(), "owner", "repo", "../secrets"
        )
    assert error.value.status_code == 422


def test_workspace_lists_only_bounded_repository_metadata(monkeypatch):
    from uuid import uuid4
    from types import SimpleNamespace

    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "secret-token")
    monkeypatch.setattr(connectors, "_github_api_get", lambda token, path, params=None: [
        {"id": 1, "full_name": "merveilmubiayi-web/Harmonia", "name": "Harmonia",
         "owner": {"login": "merveilmubiayi-web"}, "private": True,
         "default_branch": "main", "description": "Application", "html_url": "https://github.com/merveilmubiayi-web/Harmonia",
         "updated_at": "2026-12-10T10:00:00Z"}
    ])

    result = connectors.list_github_repositories(SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4())

    assert len(result) == 1
    assert result[0]["full_name"] == "merveilmubiayi-web/Harmonia"
    assert result[0]["private"] is True
    assert "secret-token" not in str(result)


def test_workspace_reads_utf8_text_file_from_github(monkeypatch):
    import base64
    from uuid import uuid4
    from types import SimpleNamespace

    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "secret-token")
    monkeypatch.setattr(connectors, "_github_api_get", lambda *args: {
        "type": "file", "name": "README.md", "path": "README.md", "sha": "abc123",
        "size": 8, "encoding": "base64",
        "content": base64.b64encode("Harmonia".encode()).decode(),
        "html_url": "https://github.com/owner/repo/blob/main/README.md",
    })

    result = connectors.read_github_repository_file(
        SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4(), "owner", "repo", "README.md"
    )

    assert result["content"] == "Harmonia"
    assert result["sha"] == "abc123"
    assert "secret-token" not in str(result)


def test_workspace_rejects_binary_and_oversized_files(monkeypatch):
    from fastapi import HTTPException
    from uuid import uuid4
    from types import SimpleNamespace

    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "secret-token")
    actor, org, conn = SimpleNamespace(id=uuid4()), uuid4(), SimpleNamespace()

    monkeypatch.setattr(connectors, "_github_api_get", lambda *args: {
        "type": "file", "size": 3, "encoding": "base64", "content": "AP8A"
    })
    with pytest.raises(HTTPException) as binary:
        connectors.read_github_repository_file(conn, actor, org, "owner", "repo", "binary.dat")
    assert binary.value.status_code == 415

    monkeypatch.setattr(connectors, "_github_api_get", lambda *args: {
        "type": "file", "size": 1_000_001, "encoding": "base64", "content": "QQ=="
    })
    with pytest.raises(HTTPException) as large:
        connectors.read_github_repository_file(conn, actor, org, "owner", "repo", "large.txt")
    assert large.value.status_code == 413


def test_workspace_blocks_secret_and_workflow_paths():
    from fastapi import HTTPException

    for path in [".env", ".env.production", "secrets/credentials.json", "id_rsa", "private.pem", ".github/workflows/deploy.yml"]:
        with pytest.raises(HTTPException) as error:
            connectors._validate_workspace_path(path)
        assert error.value.status_code == 403


def test_workspace_commit_requires_current_file_sha(monkeypatch):
    from fastapi import HTTPException
    from types import SimpleNamespace
    from uuid import uuid4

    calls = []
    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "secret-token")
    monkeypatch.setattr(connectors, "_github_api_get", lambda token, path, params=None: (
        {"default_branch": "main"} if path == "/repos/owner/repo" else
        {"type": "file", "sha": "new-sha", "size": 4}
    ))
    monkeypatch.setattr(connectors, "_github_api_put", lambda *args: calls.append(args))
    with pytest.raises(HTTPException) as error:
        connectors.write_github_repository_file(
            SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4(),
            "owner", "repo", "README.md", "old-sha", "new content", "Update README",
        )
    assert error.value.status_code == 409
    assert calls == []


def test_workspace_commit_writes_only_after_confirmed_service_call(monkeypatch):
    import base64
    from types import SimpleNamespace
    from uuid import uuid4

    captured = {}
    class FakeConnection:
        def commit(self):
            captured["committed"] = True

    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "secret-token")
    def fake_get(token, path, params=None):
        if path == "/repos/owner/repo":
            return {"default_branch": "main"}
        return {"type": "file", "sha": "current-sha", "size": 10}
    def fake_put(token, path, payload):
        captured.update({"token": token, "path": path, "payload": payload})
        return {"commit": {"sha": "commit-123", "html_url": "https://github.com/owner/repo/commit/commit-123"},
                "content": {"sha": "new-content-sha"}}
    monkeypatch.setattr(connectors, "_github_api_get", fake_get)
    monkeypatch.setattr(connectors, "_github_api_put", fake_put)
    monkeypatch.setattr(connectors, "record_event", lambda *args: captured.update({"audit": args[4]}))

    result = connectors.write_github_repository_file(
        FakeConnection(), SimpleNamespace(id=uuid4()), uuid4(),
        "owner", "repo", "README.md", "current-sha", "Nouvelle version", "Mise à jour README",
    )

    assert captured["payload"]["branch"] == "main"
    assert captured["payload"]["sha"] == "current-sha"
    assert base64.b64decode(captured["payload"]["content"]).decode() == "Nouvelle version"
    assert captured["audit"]["path"] == "README.md"
    assert captured["audit"]["commit_sha"] == "commit-123"
    assert captured["committed"] is True
    assert result["commit_sha"] == "commit-123"
    assert "secret-token" not in str(result)


def test_workspace_lists_github_action_checks_without_exposing_credentials(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "never-return-this-token")
    monkeypatch.setattr(connectors, "_github_api_get", lambda token, path, params=None: {
        "check_runs": [{
            "id": 123, "name": "Validate Harmonia integration", "status": "completed",
            "conclusion": "success", "html_url": "https://github.com/owner/repo/actions/runs/1",
            "started_at": "2026-12-10T10:00:00Z", "completed_at": "2026-12-10T10:01:00Z",
            "output": {"title": "Tests failed", "summary": "1 assertion failed", "text": "Expected 200, got 500"},
        }]
    })

    checks = connectors.list_github_commit_checks(
        SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4(), "owner", "repo", "abcdef1234567"
    )

    assert checks[0]["name"] == "Validate Harmonia integration"
    assert checks[0]["conclusion"] == "success"
    assert checks[0]["output_title"] == "Tests failed"
    assert "Expected 200" in checks[0]["output_text"]
    assert "never-return-this-token" not in str(checks)


def test_workspace_rejects_invalid_commit_sha_for_checks(monkeypatch):
    from fastapi import HTTPException
    from types import SimpleNamespace
    from uuid import uuid4

    monkeypatch.setattr(connectors, "_github_workspace_token", lambda *args: "never-used")
    with pytest.raises(HTTPException) as error:
        connectors.list_github_commit_checks(
            SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4(), "owner", "repo", "not-a-sha!"
        )
    assert error.value.status_code == 422


def test_scope_upgrade_keeps_existing_connected_credentials_until_callback(monkeypatch):
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlparse
    from uuid import uuid4

    connection_id = uuid4()
    calls = []

    class Result:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def execute(self, query, params=None):
            normalized = " ".join(query.split()).lower()
            calls.append(normalized)
            if normalized.startswith("select id, status from public.connector_connections"):
                return Result({"id": connection_id, "status": "connected"})
            return Result()

        def commit(self):
            calls.append("commit")

    actor = SimpleNamespace(id=uuid4())
    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: {"role": "owner"})
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(
        google_client_id="google-client-id",
        google_client_secret="google-client-secret",
        connector_oauth_redirect_base_url="https://api.example.test",
        connector_encryption_key="eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHg",
    ))

    result = connectors.start_oauth(
        FakeConnection(), actor, uuid4(), "gmail", "personal"
    )

    assert result["provider"] == "gmail"
    assert "delete from public.connector_credentials" not in " ".join(calls)
    assert not any(
        query.startswith("update public.connector_connections set status='pending'")
        for query in calls
    )
    params = parse_qs(urlparse(result["authorization_url"]).query)
    assert params["prompt"] == ["consent"]
    assert "https://www.googleapis.com/auth/gmail.compose" in params["scope"][0]


@pytest.mark.parametrize("provider", ["google_drive", "gmail", "google_calendar"])
def test_google_oauth_missing_scope_metadata_grants_no_assumed_permissions(provider):
    assert connectors._extract_granted_scopes(provider, {"access_token": "opaque"}) == []


@pytest.mark.parametrize("provider,scope", [
    ("gmail", "https://www.googleapis.com/auth/gmail.readonly"),
    ("google_drive", "https://www.googleapis.com/auth/drive.file"),
    ("google_calendar", "https://www.googleapis.com/auth/calendar.events"),
])
def test_google_oauth_persists_only_explicitly_reported_scopes(provider, scope):
    granted = connectors._extract_granted_scopes(provider, {"scope": scope})
    assert granted == [scope]
    assert len(granted) == 1


def test_non_google_provider_without_scope_metadata_keeps_read_only_compatibility():
    assert connectors._extract_granted_scopes("notion", {"access_token": "opaque"}) == ["read_content"]

def test_oauth_callback_commits_state_consumption_before_token_exchange(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    connection_id, organization_id, user_id = uuid4(), uuid4(), uuid4()
    events = []

    class Cursor:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def execute(self, query, params=None):
            normalized = " ".join(query.split()).lower()
            if normalized.startswith("update public.connector_oauth_states"):
                return Cursor({
                    "organization_id": organization_id,
                    "user_id": user_id,
                    "scope": "personal",
                    "connection_id": connection_id,
                    "code_verifier_ciphertext": None,
                    "redirect_uri": "https://api.example.test/callback",
                })
            if normalized.startswith("select id from public.connector_connections"):
                return Cursor({"id": connection_id})
            return Cursor()

        def commit(self):
            events.append("commit")

    class Response:
        status_code = 200
        is_success = True

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "scope": "https://www.googleapis.com/auth/gmail.compose",
                "expires_in": 3600,
            }

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            assert "commit" in events
            events.append("token_exchange")
            return Response()

        async def get(self, *args, **kwargs):
            return SimpleNamespace(is_success=False)

    monkeypatch.setattr(connectors.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: {"role": "member"})
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(
        google_client_id="client-id", google_client_secret="client-secret"
    ))
    monkeypatch.setattr(connectors, "encrypt_token", lambda *args, **kwargs: b"encrypted")
    monkeypatch.setattr(connectors, "record_event", lambda *args, **kwargs: None)

    asyncio.run(connectors.finish_oauth(FakeConnection(), "gmail", "authorization-code", "one-time-state"))

    assert events.index("commit") < events.index("token_exchange")

def test_google_oauth_scopes_keep_features_with_minimal_calendar_permissions():
    # Drive search needs broad read access; Drive mutations are limited to
    # Harmonia-created files and use drive.file.
    assert connectors.OAUTH["google_drive"]["scopes"] == [
        "https://www.googleapis.com/auth/drive.readonly",
        "https://www.googleapis.com/auth/drive.file",
    ]

    # Gmail search/read and draft/send are both existing product features.
    assert connectors.OAUTH["gmail"]["scopes"] == [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.compose",
    ]

    # calendar.events already covers event read/write operations; requesting
    # calendar.events.readonly alongside it is redundant.
    assert connectors.OAUTH["google_calendar"]["scopes"] == [
        "https://www.googleapis.com/auth/calendar.events",
    ]


def test_google_connector_catalog_exposes_only_the_declared_scopes(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(
        google_client_id="client-id",
        google_client_secret="client-secret",
        connector_oauth_redirect_base_url="https://api.example.test",
    ))
    catalog = {item["provider"]: item for item in connectors.list_catalog()}
    for provider in ("google_drive", "gmail", "google_calendar"):
        assert catalog[provider]["scopes"] == connectors.OAUTH[provider]["scopes"]
