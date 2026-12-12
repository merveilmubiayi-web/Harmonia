import sys
from base64 import urlsafe_b64encode
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services import connectors


class FakeConnection:
    def __init__(self, *, existing=None, credential=None):
        self.existing = existing
        self.credential = credential
        self.calls = []
        self.events = []
        self.committed = False

    def execute(self, query, params=None):
        self.calls.append((query, params))
        if "select id from public.connector_connections" in query:
            return SimpleNamespace(fetchone=lambda: self.existing)
        if "insert into public.connector_connections" in query:
            return SimpleNamespace(fetchone=lambda: {"id": connection_id})
        if "select c.id, cr.access_token_ciphertext, cr.token_type" in query:
            return SimpleNamespace(fetchone=lambda: self.credential)
        return SimpleNamespace(fetchone=lambda: None, fetchall=lambda: [])

    def commit(self):
        self.committed = True


connection_id = uuid4()


def configure_crypto(monkeypatch):
    key = urlsafe_b64encode(b"z" * 32).decode().rstrip("=")
    monkeypatch.setattr(connectors, "get_settings", lambda: SimpleNamespace(connector_encryption_key=key))


def test_connect_api_key_encrypts_secret_and_audits_only_metadata(monkeypatch):
    configure_crypto(monkeypatch)
    actor = SimpleNamespace(id=uuid4())
    organization_id = uuid4()
    conn = FakeConnection()
    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: {"role": "owner"})
    monkeypatch.setattr(connectors, "require_capability", lambda *args: None)
    monkeypatch.setattr(connectors, "record_event", lambda *args: conn.events.append(args))

    result = connectors.connect_api_key(
        conn, actor, organization_id, "tavily", "organization",
        {"api_key": "tvly-secret-value"}, "Research workspace",
    )

    assert result["status"] == "connected"
    assert result["provider"] == "tavily"
    assert conn.committed is True
    credential_insert = next(params for query, params in conn.calls if "insert into public.connector_credentials" in query)
    ciphertext = credential_insert[1]
    assert b"tvly-secret-value" not in ciphertext
    assert connectors.decrypt_token(ciphertext, associated_data=str(connection_id).encode()) == '{"api_key":"tvly-secret-value"}'
    assert "tvly-secret-value" not in repr(conn.events)


def test_connect_api_key_rejects_wrong_credential_fields(monkeypatch):
    actor = SimpleNamespace(id=uuid4())
    with pytest.raises(HTTPException) as exc:
        connectors.connect_api_key(
            FakeConnection(), actor, uuid4(), "tavily", "personal",
            {"token": "not-an-api-key"},
        )
    assert exc.value.status_code == 422


def test_load_api_key_credentials_decrypts_only_tenant_connection(monkeypatch):
    configure_crypto(monkeypatch)
    actor = SimpleNamespace(id=uuid4())
    org_id = uuid4()
    ciphertext = connectors.encrypt_token('{"api_key":"tenant-secret"}', associated_data=str(connection_id).encode())
    conn = FakeConnection(credential={
        "id": connection_id,
        "access_token_ciphertext": ciphertext,
        "token_type": "mcp_api_key_json",
    })
    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: {"role": "member"})

    result = connectors.load_api_key_credentials(conn, actor, org_id, "tavily")
    assert result == {"api_key": "tenant-secret"}


def test_api_key_connector_catalog_is_marked_as_tenant_scoped():
    catalog = {item["provider"]: item for item in connectors.list_catalog()}
    assert catalog["tavily"]["auth_type"] == "api_key"
    assert catalog["firecrawl"]["credential_fields"][0]["name"] == "api_key"
    assert catalog["tavily"]["scopes"] == ["mcp:read"]


def test_load_api_key_credentials_denies_cross_tenant_access(monkeypatch):
    actor = SimpleNamespace(id=uuid4())
    conn = FakeConnection()
    monkeypatch.setattr(connectors, "get_active_membership", lambda *args: None)

    with pytest.raises(HTTPException) as exc:
        connectors.load_api_key_credentials(conn, actor, uuid4(), "tavily")

    assert exc.value.status_code == 404
    assert conn.calls == []
