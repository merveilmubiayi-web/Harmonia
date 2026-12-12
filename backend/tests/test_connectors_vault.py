from base64 import urlsafe_b64encode
from types import SimpleNamespace

import pytest

from app.services import connectors


def test_connector_catalog_has_expected_providers():
    providers = {item["provider"] for item in connectors.list_catalog()}
    assert {"google_drive", "gmail", "google_calendar", "microsoft_365", "slack", "notion", "hubspot", "github", "jira", "ayrshare"} <= providers


def test_token_encryption_round_trip(monkeypatch):
    key = urlsafe_b64encode(b"x" * 32).decode().rstrip("=")
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(connector_encryption_key=key))
    encrypted = connectors.encrypt_token("oauth-access-token", associated_data=b"connection-1")
    assert b"oauth-access-token" not in encrypted
    assert connectors.decrypt_token(encrypted, associated_data=b"connection-1") == "oauth-access-token"


def test_token_ciphertext_is_bound_to_connection(monkeypatch):
    key = urlsafe_b64encode(b"y" * 32).decode().rstrip("=")
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(connector_encryption_key=key))
    encrypted = connectors.encrypt_token("secret", associated_data=b"connection-a")
    with pytest.raises(Exception):
        connectors.decrypt_token(encrypted, associated_data=b"connection-b")


def test_encryption_fails_closed_without_key(monkeypatch):
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(connector_encryption_key=None))
    with pytest.raises(RuntimeError, match="not configured"):
        connectors.encrypt_token("secret", associated_data=b"connection")

def test_api_key_connection_is_encrypted_and_scoped(monkeypatch):
    from uuid import uuid4

    connection_id = uuid4()

    class FakeConnection:
        def __init__(self):
            self.calls = []
            self.committed = False

        def execute(self, query, params=()):
            self.calls.append((query, params))
            if "select id from public.connector_connections" in query:
                return SimpleNamespace(fetchone=lambda: None)
            if "insert into public.connector_connections" in query:
                return SimpleNamespace(fetchone=lambda: {"id": connection_id})
            return SimpleNamespace(fetchone=lambda: None)

        def commit(self):
            self.committed = True

    conn = FakeConnection()
    actor = SimpleNamespace(id=uuid4())
    organization_id = uuid4()
    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: {"role": "owner"})
    monkeypatch.setattr(connectors, "require_capability", lambda *args: None)
    monkeypatch.setattr(connectors, "encrypt_token", lambda token, associated_data: b"ciphertext")

    result = connectors.connect_api_key(
        conn, actor, organization_id, "tavily", "tvly-test-secret-123", "organization", "Research"
    )

    assert result == {
        "id": str(connection_id),
        "provider": "tavily",
        "scope": "organization",
        "status": "connected",
        "account_label": "Research",
    }
    credential_write = next(call for call in conn.calls if "insert into public.connector_credentials" in call[0])
    assert b"ciphertext" in credential_write[1]
    assert "tvly-test-secret-123" not in repr(conn.calls)
    assert conn.committed


def test_api_key_connection_rejects_non_api_key_provider(monkeypatch):
    from uuid import uuid4
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        connectors.connect_api_key(
            SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4(), "github", "ghp-test-secret-123"
        )
    assert exc.value.status_code == 422


def test_tenant_api_key_provider_search_adapters_are_registered():
    assert {"tavily", "firecrawl", "serper", "apollo", "linear", "stripe", "flutterwave", "paystack", "hunter", "resend", "jira", "ayrshare"} <= connectors.API_KEY_MCP_PROVIDERS

def test_connector_catalog_exposes_api_key_auth_modes(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(connector_oauth_redirect_base_url="https://api.example.test"))
    items = {item["provider"]: item for item in connectors.list_catalog()}
    for provider in ("tavily", "firecrawl", "serper", "apollo", "linear", "stripe", "flutterwave", "paystack", "hunter", "resend", "jira", "ayrshare"):
        assert items[provider]["auth_type"] == "api_key"
        assert items[provider]["configured"] is True
        assert items[provider]["scopes"] == ["api_key", "read"]
    assert items["google_drive"]["auth_type"] == "oauth"

@pytest.mark.parametrize(
    ("provider", "payload"),
    [
        ("stripe", {"data": [{"id": "cus_test", "name": "Ada", "email": "ada@example.test"}]}),
        ("flutterwave", {"data": {"id": 123, "status": "successful", "amount": 20, "currency": "USD", "tx_ref": "tx-test"}}),
        ("paystack", {"data": {"id": 456, "status": "success", "amount": 2000, "currency": "NGN", "reference": "ref-test"}}),
        ("hunter", {"data": {"emails": [{"value": "ada@example.test", "first_name": "Ada", "last_name": "Lovelace", "position": "Engineer"}]}}),
        ("resend", {"id": "email_test", "from": "a@example.test", "to": ["b@example.test"], "subject": "Hello", "last_event": "delivered"}),
    ],
)
def test_read_only_financial_and_sales_provider_adapters(monkeypatch, provider, payload):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return payload

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.headers = kwargs.get("headers", {})

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(connectors.httpx, "Client", FakeClient)
    results = connectors._provider_search(provider, "tenant-secret-test", "search-term")
    assert len(results) == 1
    assert results[0]["title"]
    assert "tenant-secret-test" not in repr(results)


def test_jira_api_credentials_are_validated_and_encrypted(monkeypatch):
    import json
    from uuid import uuid4

    connection_id = uuid4()
    captured = {}
    class FakeConnection:
        def __init__(self):
            self.calls = []
        def execute(self, query, params=()):
            self.calls.append((query, params))
            if "select id from public.connector_connections" in query:
                return SimpleNamespace(fetchone=lambda: None)
            if "insert into public.connector_connections" in query:
                return SimpleNamespace(fetchone=lambda: {"id": connection_id})
            return SimpleNamespace(fetchone=lambda: None)
        def commit(self):
            pass

    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: {"role": "owner"})
    monkeypatch.setattr(connectors, "require_capability", lambda *args: None)
    monkeypatch.setattr(connectors, "encrypt_token", lambda value, associated_data: (captured.__setitem__("secret", value), b"ciphertext")[1])
    payload = json.dumps({
        "site_url": "https://example.atlassian.net",
        "email": "member@example.test",
        "api_token": "jira-api-token-secret",
    })
    result = connectors.connect_api_key(
        FakeConnection(), SimpleNamespace(id=uuid4()), uuid4(), "jira", payload, "organization"
    )
    assert result["status"] == "connected"
    assert result["account_label"] == "https://example.atlassian.net"
    assert json.loads(captured["secret"])["api_token"] == "jira-api-token-secret"


def test_jira_api_credentials_reject_untrusted_hosts():
    import json
    from uuid import uuid4
    from fastapi import HTTPException

    payload = json.dumps({
        "site_url": "https://attacker.example/path",
        "email": "member@example.test",
        "api_token": "jira-api-token-secret",
    })
    with pytest.raises(HTTPException) as exc:
        connectors.connect_api_key(
            SimpleNamespace(), SimpleNamespace(id=uuid4()), uuid4(), "jira", payload
        )
    assert exc.value.status_code == 422


def test_ayrshare_api_credentials_are_encrypted_as_one_tenant_secret(monkeypatch):
    import json
    from uuid import uuid4

    connection_id = uuid4()
    captured = {}
    class FakeConnection:
        def execute(self, query, params=()):
            if "select id from public.connector_connections" in query:
                return SimpleNamespace(fetchone=lambda: None)
            if "insert into public.connector_connections" in query:
                return SimpleNamespace(fetchone=lambda: {"id": connection_id})
            return SimpleNamespace(fetchone=lambda: None)
        def commit(self):
            pass

    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: {"role": "owner"})
    monkeypatch.setattr(connectors, "require_capability", lambda *args: None)
    monkeypatch.setattr(connectors, "encrypt_token", lambda value, associated_data: (captured.__setitem__("secret", value), b"ciphertext")[1])
    payload = json.dumps({"api_key": "ayrshare-api-secret", "profile_key": "profile-secret"})
    result = connectors.connect_api_key(
        FakeConnection(), SimpleNamespace(id=uuid4()), uuid4(), "ayrshare", payload, "organization"
    )
    assert result["status"] == "connected"
    stored = json.loads(captured["secret"])
    assert stored == {"api_key": "ayrshare-api-secret", "profile_key": "profile-secret"}
