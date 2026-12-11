from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import web_push


class FakeConnection:
    def __init__(self):
        self.calls = []
        self.committed = False

    def execute(self, query, params=()):
        self.calls.append((query, params))
        return self

    def fetchone(self):
        return {"id": "subscription-id", "created_at": None}

    def commit(self):
        self.committed = True


def test_public_key_requires_vapid_configuration(monkeypatch):
    monkeypatch.setattr(web_push, "get_settings", lambda: SimpleNamespace(web_push_vapid_public_key=None))
    with pytest.raises(HTTPException) as error:
        web_push.public_key()
    assert error.value.status_code == 503


def test_subscription_rejects_non_https_endpoint_before_database_write():
    conn = FakeConnection()
    with pytest.raises(HTTPException) as error:
        web_push.save_subscription(
            conn,
            "00000000-0000-0000-0000-000000000001",
            {"endpoint": "http://example.com", "keys": {"p256dh": "key", "auth": "secret"}},
            "test",
        )
    assert error.value.status_code == 422
    assert conn.calls == []


def test_subscription_requires_both_browser_keys():
    conn = FakeConnection()
    with pytest.raises(HTTPException) as error:
        web_push.save_subscription(
            conn,
            "00000000-0000-0000-0000-000000000001",
            {"endpoint": "https://push.example.com/subscription", "keys": {"p256dh": "key"}},
            "test",
        )
    assert error.value.status_code == 422
    assert conn.calls == []


def test_push_delivery_is_a_safe_noop_until_vapid_is_configured(monkeypatch):
    monkeypatch.setattr(
        web_push,
        "get_settings",
        lambda: SimpleNamespace(web_push_vapid_private_key=None, web_push_vapid_public_key=None),
    )
    assert web_push.send_to_user(FakeConnection(), "00000000-0000-0000-0000-000000000001", title="Test", body="Test") == 0
