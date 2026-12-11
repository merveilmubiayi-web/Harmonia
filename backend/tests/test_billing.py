from __future__ import annotations

import hashlib
import hmac

import pytest
from fastapi import HTTPException

from app.services.billing import SUPPORTED_CURRENCIES, _token_digest


def test_supported_currency_set_is_usd_and_cdf_only():
    assert SUPPORTED_CURRENCIES == {"USD", "CDF"}


@pytest.mark.parametrize("token", ["notify-token", "a" * 128, ""])
def test_notify_token_digest_is_sha256(token):
    digest = _token_digest(token)
    assert digest == hashlib.sha256(token.encode()).hexdigest()
    assert hmac.compare_digest(digest, _token_digest(token))


def test_token_digest_does_not_match_different_token():
    assert not hmac.compare_digest(_token_digest("trusted"), _token_digest("attacker"))


def test_checkout_rejects_unsupported_currency_before_provider_call():
    from app.services.billing import create_checkout

    class Conn:
        def __init__(self):
            self.queries = []
        def execute(self, query, params=()):
            self.queries.append((query, params))
            if "select role from public.memberships" in query:
                return FakeRow({"role": "owner"})
            raise AssertionError("An unsupported currency must be rejected before plan lookup.")

    class FakeRow(dict):
        pass

    class User:
        id = "00000000-0000-0000-0000-000000000001"
        email = "owner@example.test"

    from types import SimpleNamespace

    settings = SimpleNamespace(cinetpay_api_key="sk_test_example", cinetpay_api_password="test-secret")
    with pytest.raises(HTTPException) as error:
        create_checkout(Conn(), User(), "00000000-0000-0000-0000-000000000002", "starter", "EUR", settings)
    assert error.value.status_code == 422
