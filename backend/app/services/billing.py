"""CinetPay checkout and subscription lifecycle.

The browser never supplies a price or activates a subscription. Prices are read
from billing_plans, and a subscription is activated only after a verified
CinetPay webhook plus a server-to-server status lookup.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import UTC, datetime
from urllib.parse import urlparse
from uuid import uuid4

from cinetpay import (
    CinetPayClient,
    ClientConfig,
    CountryCredentials,
    PaymentRequest,
    parse_notification,
)
from fastapi import HTTPException
from psycopg import Connection

from app.auth import AuthUser
from app.config import Settings

logger = logging.getLogger(__name__)
SUPPORTED_CURRENCIES = frozenset({"USD", "CDF"})
CINETPAY_COUNTRY = "CD"


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _client(settings: Settings) -> CinetPayClient:
    if not settings.cinetpay_api_key or not settings.cinetpay_api_password:
        raise HTTPException(status_code=503, detail="Le paiement CinetPay n'est pas encore configuré.")
    return CinetPayClient(ClientConfig(credentials={
        CINETPAY_COUNTRY: CountryCredentials(
            api_key=settings.cinetpay_api_key,
            api_password=settings.cinetpay_api_password,
        ),
    }, timeout=20.0))


def list_plans(conn: Connection) -> list[dict]:
    rows = conn.execute(
        """
        select id, name, description, billing_period, price_usd, price_cdf, limits
        from public.billing_plans
        where is_active = true and price_usd is not null and price_cdf is not null
        order by display_order, name
        """
    ).fetchall()
    return [dict(row) for row in rows]


def _require_owner(conn: Connection, user: AuthUser, organization_id) -> None:
    row = conn.execute(
        """
        select role from public.memberships
        where organization_id = %s and user_id = %s and status = 'active'
        """,
        (organization_id, user.id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable.")
    if row["role"] != "owner":
        raise HTTPException(status_code=403, detail="Seul le propriétaire de l'organisation peut gérer l'abonnement.")


def create_checkout(
    conn: Connection,
    user: AuthUser,
    organization_id,
    plan_id: str,
    currency: str,
    settings: Settings,
) -> dict:
    _require_owner(conn, user, organization_id)
    normalized_currency = currency.upper()
    if normalized_currency not in SUPPORTED_CURRENCIES:
        raise HTTPException(status_code=422, detail="Devise non prise en charge. Choisissez USD ou CDF.")

    plan = conn.execute(
        """
        select id, name, billing_period, price_usd, price_cdf
        from public.billing_plans
        where id = %s and is_active = true
        """,
        (plan_id,),
    ).fetchone()
    if plan is None:
        raise HTTPException(status_code=404, detail="Offre introuvable ou indisponible.")

    amount = plan["price_usd"] if normalized_currency == "USD" else plan["price_cdf"]
    if not isinstance(amount, int) or amount < 100 or amount > 2_500_000:
        raise HTTPException(status_code=409, detail="Le tarif de cette offre n'est pas encore configuré pour cette devise.")

    transaction_id = f"HM{uuid4().hex}"  # 30 characters, unique per checkout
    inserted = conn.execute(
        """
        insert into public.billing_payments (
          organization_id, plan_id, merchant_transaction_id, amount, currency,
          status, notify_token_sha256
        ) values (%s, %s, %s, %s, %s, 'pending', %s)
        returning id
        """,
        (organization_id, plan_id, transaction_id, amount, normalized_currency, "pending"),
    ).fetchone()
    conn.commit()  # Do not hold a database transaction open during the provider request.

    try:
        client = _client(settings)
        with client:
            payment = client.payment.initialize(
                PaymentRequest(
                    currency=normalized_currency,
                    merchant_transaction_id=transaction_id,
                    amount=amount,
                    lang="fr",
                    designation=f"Harmonia - {plan['name']}",
                    client_email=user.email or "billing@harmonia.app",
                    client_first_name="Harmonia",
                    client_last_name="Client",
                    success_url=f"{settings.frontend_url.rstrip('/')}/billing/result?status=success",
                    failed_url=f"{settings.frontend_url.rstrip('/')}/billing/result?status=failed",
                    notify_url=f"{settings.cinetpay_webhook_base_url.rstrip('/')}/api/v1/billing/cinetpay/webhook",
                    channel="PUSH",
                ),
                CINETPAY_COUNTRY,
            )
        parsed = urlparse(payment.payment_url)
        if parsed.scheme != "https" or not parsed.netloc or not payment.notify_token or not payment.transaction_id:
            raise RuntimeError("Réponse CinetPay incomplète ou URL de paiement invalide.")
    except Exception as exc:
        conn.execute(
            "update public.billing_payments set status = 'failed', updated_at = now() where id = %s",
            (inserted["id"],),
        )
        logger.warning("CinetPay checkout initialization failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Impossible d'initialiser le paiement. Réessayez plus tard.") from exc

    conn.execute(
        """
        update public.billing_payments
        set provider_transaction_id = %s, notify_token_sha256 = %s,
            checkout_url = %s, updated_at = now()
        where id = %s
        """,
        (payment.transaction_id, _token_digest(payment.notify_token), payment.payment_url, inserted["id"]),
    )
    return {
        "payment_id": str(inserted["id"]),
        "merchant_transaction_id": transaction_id,
        "checkout_url": payment.payment_url,
        "amount": amount,
        "currency": normalized_currency,
    }


def process_webhook(conn: Connection, body: dict, settings: Settings) -> dict:
    try:
        notification = parse_notification(body)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Notification CinetPay invalide.") from exc

    payment_row = conn.execute(
        """
        select id, organization_id, plan_id, merchant_transaction_id,
               provider_transaction_id, notify_token_sha256, status
        from public.billing_payments
        where merchant_transaction_id = %s
        for update
        """,
        (notification.merchant_transaction_id,),
    ).fetchone()
    if payment_row is None:
        raise HTTPException(status_code=404, detail="Transaction inconnue.")
    received_digest = _token_digest(notification.notify_token)
    if not hmac.compare_digest(payment_row["notify_token_sha256"], received_digest):
        raise HTTPException(status_code=401, detail="Notification non autorisée.")
    if payment_row["status"] == "succeeded":
        return {"received": True, "status": "succeeded"}
    if payment_row["provider_transaction_id"] != notification.transaction_id:
        raise HTTPException(status_code=409, detail="Identifiant de transaction incohérent.")

    client = _client(settings)
    try:
        with client:
            status = client.payment.get_status(notification.transaction_id, CINETPAY_COUNTRY)
    except Exception as exc:
        logger.warning("CinetPay status verification failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Vérification du paiement momentanément indisponible.") from exc

    if status.merchant_transaction_id != payment_row["merchant_transaction_id"] or status.transaction_id != notification.transaction_id:
        raise HTTPException(status_code=409, detail="La confirmation CinetPay ne correspond pas à cette commande.")

    provider_status = str(status.status).upper()
    if provider_status == "SUCCESS":
        plan = conn.execute(
            "select billing_period from public.billing_plans where id = %s",
            (payment_row["plan_id"],),
        ).fetchone()
        if plan is None:
            raise HTTPException(status_code=409, detail="Offre associée introuvable.")
        active = conn.execute(
            """
            select id from public.billing_subscriptions
            where organization_id = %s and status = 'active'
            order by expires_at desc limit 1 for update
            """,
            (payment_row["organization_id"],),
        ).fetchone()
        if active:
            conn.execute(
                """
                update public.billing_subscriptions
                set plan_id = %s, currency = (
                    select currency from public.billing_payments where id = %s
                ),
                expires_at = case when %s = 'year' then greatest(expires_at, now()) + interval '1 year'
                                   else greatest(expires_at, now()) + interval '1 month' end,
                updated_at = now()
                where id = %s
                """,
                (payment_row["plan_id"], payment_row["id"], plan["billing_period"], active["id"]),
            )
            subscription_id = active["id"]
        else:
            subscription = conn.execute(
                """
                insert into public.billing_subscriptions (
                  organization_id, plan_id, status, currency, expires_at
                )
                select %s, %s, 'active', p.currency,
                  case when bp.billing_period = 'year' then now() + interval '1 year'
                       else now() + interval '1 month' end
                from public.billing_payments p
                join public.billing_plans bp on bp.id = p.plan_id
                where p.id = %s
                returning id
                """,
                (payment_row["organization_id"], payment_row["plan_id"], payment_row["id"]),
            ).fetchone()
            subscription_id = subscription["id"]
        conn.execute(
            """
            update public.billing_payments
            set status = 'succeeded', paid_at = now(), subscription_id = %s, updated_at = now()
            where id = %s
            """,
            (subscription_id, payment_row["id"]),
        )
        return {"received": True, "status": "succeeded"}
    if provider_status == "FAILED":
        conn.execute(
            "update public.billing_payments set status = 'failed', updated_at = now() where id = %s",
            (payment_row["id"],),
        )
        return {"received": True, "status": "failed"}
    return {"received": True, "status": "pending"}


def get_subscription(conn: Connection, user: AuthUser, organization_id) -> dict | None:
    _require_owner(conn, user, organization_id)
    row = conn.execute(
        """
        select s.id, s.plan_id, p.name as plan_name, s.status, s.currency,
               s.started_at, s.expires_at
        from public.billing_subscriptions s
        join public.billing_plans p on p.id = s.plan_id
        where s.organization_id = %s and s.status = 'active'
        order by s.expires_at desc limit 1
        """,
        (organization_id,),
    ).fetchone()
    return dict(row) if row else None
