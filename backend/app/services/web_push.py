"""Web Push subscription storage and delivery (VAPID)."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection

from app.config import get_settings

logger = logging.getLogger(__name__)


def public_key() -> str:
    key = get_settings().web_push_vapid_public_key
    if not key:
        raise HTTPException(status_code=503, detail="Les notifications push ne sont pas encore configurées.")
    return key


def save_subscription(conn: Connection, user_id: UUID, payload: dict, user_agent: str | None) -> dict:
    endpoint = payload.get("endpoint")
    keys = payload.get("keys") or {}
    p256dh, auth = keys.get("p256dh"), keys.get("auth")
    if not isinstance(endpoint, str) or not endpoint.startswith("https://") or len(endpoint) > 4096:
        raise HTTPException(status_code=422, detail="Adresse de notification invalide.")
    if not isinstance(p256dh, str) or not isinstance(auth, str) or len(p256dh) > 512 or len(auth) > 512:
        raise HTTPException(status_code=422, detail="Clés de notification invalides.")
    expiration = payload.get("expirationTime")
    expiration_time = None
    if isinstance(expiration, (int, float)) and not isinstance(expiration, bool):
        expiration_time = datetime.fromtimestamp(expiration / 1000, tz=timezone.utc)
    row = conn.execute(
        """insert into public.web_push_subscriptions
           (user_id, endpoint, p256dh, auth, expiration_time, user_agent)
           values (%s, %s, %s, %s, %s, %s)
           on conflict (endpoint) do update set
             user_id = excluded.user_id, p256dh = excluded.p256dh, auth = excluded.auth,
             expiration_time = excluded.expiration_time, user_agent = excluded.user_agent,
             updated_at = now()
           returning id, created_at""",
        (user_id, endpoint, p256dh, auth, expiration_time, (user_agent or "")[:500]),
    ).fetchone()
    conn.commit()
    return {"id": str(row["id"]), "saved": True}


def delete_subscription(conn: Connection, user_id: UUID, endpoint: str) -> dict:
    conn.execute(
        "delete from public.web_push_subscriptions where user_id = %s and endpoint = %s",
        (user_id, endpoint),
    )
    conn.commit()
    return {"deleted": True}


def send_to_user(conn: Connection, user_id: UUID, *, title: str, body: str, url: str = "/") -> int:
    settings = get_settings()
    if not settings.web_push_vapid_private_key or not settings.web_push_vapid_public_key:
        return 0
    rows = conn.execute(
        """select id, endpoint, p256dh, auth
           from public.web_push_subscriptions where user_id = %s""",
        (user_id,),
    ).fetchall()
    if not rows:
        return 0
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        logger.error("pywebpush is not installed; push delivery skipped")
        return 0

    sent = 0
    for row in rows:
        subscription = {
            "endpoint": row["endpoint"],
            "keys": {"p256dh": row["p256dh"], "auth": row["auth"]},
        }
        try:
            webpush(
                subscription_info=subscription,
                data=json.dumps({"title": title, "body": body, "url": url}, ensure_ascii=False),
                vapid_private_key=settings.web_push_vapid_private_key,
                vapid_claims={"sub": settings.web_push_vapid_subject or settings.frontend_url},
                ttl=60 * 60 * 24,
                timeout=10,
            )
            sent += 1
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (404, 410):
                conn.execute("delete from public.web_push_subscriptions where id = %s", (row["id"],))
            logger.warning("Web Push delivery failed (status=%s)", status_code)
        except Exception as exc:
            logger.warning("Web Push delivery failed (%s)", type(exc).__name__)
    conn.commit()
    return sent
