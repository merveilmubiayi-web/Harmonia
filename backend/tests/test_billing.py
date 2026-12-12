from __future__ import annotations

import hashlib
import hmac

import pytest
from fastapi import HTTPException

from app.services.billing import SUPPORTED_CURRENCIES, _provider_amount_matches, _token_digest


class FakeResult(dict):
    def fetchone(self):
        return self


class EmptyResult:
    def fetchone(self):
        return None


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

    class FakeRow(FakeResult):
        pass

    class User:
        id = "00000000-0000-0000-0000-000000000001"
        email = "owner@example.test"

    from types import SimpleNamespace

    settings = SimpleNamespace(cinetpay_enabled=True, cinetpay_api_key="sk_test_example", cinetpay_api_password="test-secret")
    with pytest.raises(HTTPException) as error:
        create_checkout(Conn(), User(), "00000000-0000-0000-0000-000000000002", "starter", "EUR", settings)
    assert error.value.status_code == 422



def test_duplicate_success_webhook_is_idempotent_without_provider_call():
    from types import SimpleNamespace

    from app.services.billing import process_webhook

    class Conn:
        def execute(self, query, params=()):
            assert "from public.billing_payments" in query.lower()
            return FakeResult({
                "id": "payment-id",
                "organization_id": "org-id",
                "plan_id": "starter",
                "merchant_transaction_id": "HM123",
                "provider_transaction_id": "provider-123",
                "notify_token_sha256": _token_digest("valid-notify-token"),
                "billing_period": "month",
                "status": "succeeded",
            })

    result = process_webhook(
        Conn(),
        {
            "notify_token": "valid-notify-token",
            "merchant_transaction_id": "HM123",
            "transaction_id": "provider-123",
        },
        SimpleNamespace(cinetpay_enabled=True),
    )
    assert result == {"received": True, "status": "succeeded"}


def test_webhook_rejects_invalid_notification_token():
    from types import SimpleNamespace

    from app.services.billing import process_webhook

    class Conn:
        def execute(self, query, params=()):
            return FakeResult({
                "id": "payment-id",
                "organization_id": "org-id",
                "plan_id": "starter",
                "merchant_transaction_id": "HM123",
                "provider_transaction_id": "provider-123",
                "notify_token_sha256": _token_digest("real-secret"),
                "billing_period": "month",
                "status": "pending",
            })

    with pytest.raises(HTTPException) as error:
        process_webhook(
            Conn(),
            {
                "notify_token": "wrong-secret",
                "merchant_transaction_id": "HM123",
                "transaction_id": "provider-123",
            },
            SimpleNamespace(cinetpay_enabled=True),
        )
    assert error.value.status_code == 401


def test_only_organization_owner_can_manage_billing():
    from app.services.billing import _require_owner

    class Conn:
        def execute(self, query, params=()):
            return FakeResult({"role": "admin"})

    class User:
        id = "00000000-0000-0000-0000-000000000001"

    with pytest.raises(HTTPException) as error:
        _require_owner(Conn(), User(), "00000000-0000-0000-0000-000000000002")
    assert error.value.status_code == 403


def test_expired_subscription_is_not_reported_as_active():
    from app.services.billing import get_subscription

    class Conn:
        def __init__(self):
            self.calls = 0
            self.subscription_query = ""

        def execute(self, query, params=()):
            self.calls += 1
            if self.calls == 1:
                return FakeResult({"role": "owner"})
            self.subscription_query = " ".join(query.split())
            assert "expires_at > now()" in self.subscription_query
            return EmptyResult()

    class User:
        id = "00000000-0000-0000-0000-000000000001"

    conn = Conn()
    assert get_subscription(conn, User(), "00000000-0000-0000-0000-000000000002") is None
    assert "status = 'active'" in conn.subscription_query



@pytest.mark.parametrize(
    ("provider_amount", "provider_currency", "expected"),
    [
        (1200, "USD", True),
        ("1200", "USD", True),
        (1200, "CDF", False),
        (1201, "USD", False),
        (None, "USD", False),
        (True, "USD", False),
        ("1200.00", "USD", False),
    ],
)
def test_provider_amount_and_currency_must_match_order(provider_amount, provider_currency, expected):
    from types import SimpleNamespace

    payment = {"amount": 1200, "currency": "USD"}
    status = SimpleNamespace(amount=provider_amount, currency=provider_currency)
    assert _provider_amount_matches(status, payment) is expected


def test_provider_status_without_amount_or_currency_fails_closed():
    from types import SimpleNamespace

    payment = {"amount": 1200, "currency": "USD"}
    assert not _provider_amount_matches(SimpleNamespace(status="SUCCESS"), payment)



def test_success_webhook_without_verified_amount_does_not_activate_subscription(monkeypatch):
    from types import SimpleNamespace

    import app.services.billing as billing

    class PaymentApi:
        def get_status(self, transaction_id, country):
            return SimpleNamespace(
                status="SUCCESS",
                merchant_transaction_id="HM123",
                transaction_id="provider-123",
            )

    class FakeClient:
        def __init__(self, config):
            self.payment = PaymentApi()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class Conn:
        def __init__(self):
            self.calls = []
            self.commits = 0

        def execute(self, query, params=()):
            self.calls.append(query.lower())
            return FakeResult({
                "id": "payment-id",
                "organization_id": "org-id",
                "plan_id": "starter",
                "merchant_transaction_id": "HM123",
                "provider_transaction_id": "provider-123",
                "notify_token_sha256": _token_digest("valid-notify-token"),
                "billing_period": "month",
                "amount": 1200,
                "currency": "USD",
                "status": "pending",
            })

        def commit(self):
            self.commits += 1

    monkeypatch.setattr(billing, "CinetPayClient", FakeClient)
    monkeypatch.setattr(
        billing,
        "parse_notification",
        lambda body: SimpleNamespace(
            merchant_transaction_id="HM123",
            transaction_id="provider-123",
            notify_token="valid-notify-token",
        ),
    )
    settings = SimpleNamespace(
        cinetpay_enabled=True,
        cinetpay_api_key="sk_test_example",
        cinetpay_api_password="test-secret",
    )
    conn = Conn()

    with pytest.raises(HTTPException) as error:
        billing.process_webhook(conn, {}, settings)

    assert error.value.status_code == 409
    assert conn.commits == 1
    assert not any("insert into public.billing_subscriptions" in query for query in conn.calls)



def test_real_payments_are_disabled_even_when_credentials_exist():
    from types import SimpleNamespace
    from app.services.billing import create_checkout

    class Conn:
        def execute(self, query, params=()):
            if "select role from public.memberships" in query:
                return FakeResult({"role": "owner"})
            raise AssertionError("Disabled checkout must not query plans or create payments.")

    class User:
        id = "00000000-0000-0000-0000-000000000001"
        email = "owner@example.test"

    settings = SimpleNamespace(
        cinetpay_enabled=False,
        cinetpay_api_key="sk_test_configured",
        cinetpay_api_password="test-secret",
    )
    with pytest.raises(HTTPException) as error:
        create_checkout(Conn(), User(), "00000000-0000-0000-0000-000000000002", "starter", "USD", settings)
    assert error.value.status_code == 503


def test_webhook_cannot_activate_payments_while_feature_is_disabled():
    from types import SimpleNamespace
    from app.services.billing import process_webhook

    class Conn:
        def execute(self, query, params=()):
            raise AssertionError("Disabled webhook must not read or activate a payment.")

    assert process_webhook(Conn(), {}, SimpleNamespace(cinetpay_enabled=False)) == {
        "received": True,
        "status": "disabled",
    }


