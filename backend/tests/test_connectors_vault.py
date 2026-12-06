from base64 import urlsafe_b64encode
from types import SimpleNamespace

import pytest

from app.services import connectors


def test_connector_catalog_has_expected_providers():
    providers = {item["provider"] for item in connectors.list_catalog()}
    assert {"google_drive", "gmail", "google_calendar", "microsoft_365", "slack", "notion", "hubspot", "github"} <= providers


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
