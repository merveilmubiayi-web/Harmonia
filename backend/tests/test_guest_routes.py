from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response
from starlette.requests import Request

from app import guest_routes


class FakeCursor:
    def __init__(self, row):
        self.row = row
        self.query = None
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def execute(self, query, params):
        self.query = query
        assert "public_guest_usage" in query
        assert len(params[0]) == 64
    def fetchone(self): return self.row


class FakeConnection:
    def __init__(self, row):
        self.cursor_instance = FakeCursor(row)
    def cursor(self): return self.cursor_instance
    def commit(self): pass


def make_request():
    return Request({
        "type": "http", "method": "POST", "scheme": "https",
        "path": "/api/public/chat", "query_string": b"",
        "headers": [(b"user-agent", b"pytest-agent"), (b"x-forwarded-for", b"203.0.113.10"), (b"cf-connecting-ip", b"203.0.113.20")],
        "client": ("127.0.0.1", 1234), "server": ("test", 443),
    })


def setup(monkeypatch, row={"request_count": 1}):
    monkeypatch.setenv("PUBLIC_GUEST_ENABLED", "true")
    monkeypatch.setenv("PUBLIC_GUEST_TURNSTILE_SECRET", "server-only-secret")
    monkeypatch.setenv("PUBLIC_GUEST_FINGERPRINT_SECRET", "x" * 64)
    monkeypatch.setattr(guest_routes, "get_settings", lambda: SimpleNamespace(frontend_url="https://harmonia-ia.vercel.app"))
    monkeypatch.setattr(guest_routes, "get_llm", lambda settings: SimpleNamespace(
        complete_json=lambda **kwargs: {"answer": "Harmonia aide à organiser votre PME."}
    ))
    monkeypatch.setattr(guest_routes, "_verify_turnstile", lambda *args: True)
    return FakeConnection(row)


def test_guest_chat_uses_only_guest_quota_and_returns_ephemeral_answer(monkeypatch):
    conn = setup(monkeypatch)
    result = guest_routes.public_guest_chat(
        guest_routes.GuestChatRequest(message="Que fait Harmonia ?", turnstile_token="valid"),
        make_request(), conn,
    )
    assert result == {"answer": "Harmonia aide à organiser votre PME.", "remaining_today": 4}
    assert "public_guest_usage" in conn.cursor_instance.query
    assert "request_count < 5" in conn.cursor_instance.query


def test_guest_chat_rejects_invalid_turnstile_before_quota_write(monkeypatch):
    conn = setup(monkeypatch)
    monkeypatch.setattr(guest_routes, "_verify_turnstile", lambda *args: False)
    with pytest.raises(HTTPException) as error:
        guest_routes.public_guest_chat(
            guest_routes.GuestChatRequest(message="Bonjour", turnstile_token="invalid"),
            make_request(), conn,
        )
    assert error.value.status_code == 403
    assert conn.cursor_instance.query is None


def test_quota_fingerprint_uses_cloudflare_edge_ip_not_forwarded_for_or_peer():
    first = make_request()
    second = Request({
        "type": "http", "method": "POST", "scheme": "https",
        "path": "/api/public/chat", "query_string": b"",
        "headers": [
            (b"user-agent", b"rotated-agent"),
            (b"x-forwarded-for", b"198.51.100.99"),
            (b"cf-connecting-ip", b"203.0.113.20"),
        ],
        "client": ("192.0.2.44", 9999), "server": ("test", 443),
    })
    assert guest_routes._visitor_hash(first, "s" * 64) == guest_routes._visitor_hash(second, "s" * 64)
    assert guest_routes._client_ip(second) == "203.0.113.20"


def test_client_ip_fails_closed_without_cloudflare_edge_header():
    request = Request({
        "type": "http", "method": "POST", "scheme": "https",
        "path": "/api/public/chat", "query_string": b"",
        "headers": [(b"x-forwarded-for", b"198.51.100.99")],
        "client": ("192.0.2.44", 9999), "server": ("test", 443),
    })
    with pytest.raises(HTTPException) as error:
        guest_routes._client_ip(request)
    assert error.value.status_code == 503


def test_client_ip_rejects_forwarded_ip_lists():
    request = Request({
        "type": "http", "method": "POST", "scheme": "https",
        "path": "/api/public/chat", "query_string": b"",
        "headers": [(b"cf-connecting-ip", b"203.0.113.20, 198.51.100.99")],
        "client": ("192.0.2.44", 9999), "server": ("test", 443),
    })
    with pytest.raises(HTTPException) as error:
        guest_routes._client_ip(request)
    assert error.value.status_code == 503


def test_ipv6_privacy_addresses_in_same_64_share_quota_fingerprint():
    def request_for(ip):
        return Request({
            "type": "http", "method": "POST", "scheme": "https",
            "path": "/api/public/chat", "query_string": b"",
            "headers": [(b"cf-connecting-ip", ip.encode())],
            "client": ("192.0.2.44", 443), "server": ("test", 443),
        })
    first = request_for("2001:db8:abcd:12::1")
    rotated = request_for("2001:db8:abcd:12::beef")
    other_subnet = request_for("2001:db8:abcd:13::1")
    assert guest_routes._visitor_hash(first, "s" * 64) == guest_routes._visitor_hash(rotated, "s" * 64)
    assert guest_routes._visitor_hash(first, "s" * 64) != guest_routes._visitor_hash(other_subnet, "s" * 64)


def test_guest_chat_enforces_five_message_daily_quota(monkeypatch):
    conn = setup(monkeypatch, row=None)
    with pytest.raises(HTTPException) as error:
        guest_routes.public_guest_chat(
            guest_routes.GuestChatRequest(message="Encore une question", turnstile_token="valid"),
            make_request(), conn,
        )
    assert error.value.status_code == 429


def test_guest_chat_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("PUBLIC_GUEST_ENABLED", raising=False)
    with pytest.raises(HTTPException) as error:
        guest_routes.public_guest_chat(
            guest_routes.GuestChatRequest(message="Bonjour", turnstile_token="valid"),
            make_request(), FakeConnection(None),
        )
    assert error.value.status_code == 404


def test_guest_atlas_knows_harmonia_creator(monkeypatch):
    captured = {}
    monkeypatch.setenv("PUBLIC_GUEST_ENABLED", "true")
    monkeypatch.setenv("PUBLIC_GUEST_TURNSTILE_SECRET", "server-only-secret")
    monkeypatch.setenv("PUBLIC_GUEST_FINGERPRINT_SECRET", "x" * 64)
    monkeypatch.setattr(guest_routes, "get_settings", lambda: SimpleNamespace(frontend_url="https://harmonia-ia.vercel.app"))
    def complete_json(**kwargs):
        captured.update(kwargs)
        return {"answer": "Harmonia a été développé par Merveil Tshibasu, à Kinshasa."}
    monkeypatch.setattr(guest_routes, "get_llm", lambda settings: SimpleNamespace(complete_json=complete_json))
    monkeypatch.setattr(guest_routes, "_verify_turnstile", lambda *args: True)

    result = guest_routes.public_guest_chat(
        guest_routes.GuestChatRequest(message="Qui est le créateur de Harmonia ?", turnstile_token="valid"),
        make_request(),
        FakeConnection({"request_count": 1}),
    )

    assert "Merveil Tshibasu" in captured["system"]
    assert "créé" in captured["system"]
    assert "développé" in captured["system"]
    assert "Merveil Tshibasu" in result["answer"]



@pytest.mark.parametrize(("used", "expected"), [(0, 5), (1, 4), (5, 0), (8, 0)])
def test_guest_quota_reads_authoritative_database_count_after_refresh(monkeypatch, used, expected):
    conn = setup(monkeypatch, row={"request_count": used} if used else None)
    response = Response()

    result = guest_routes.public_guest_quota(make_request(), response, conn)

    assert result == {"remaining_today": expected}
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert "SELECT request_count" in conn.cursor_instance.query
