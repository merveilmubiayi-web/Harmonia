"""Registre durable anti-doublon des actions externes approuvées.

Une action est réservée et validée en base AVANT l'appel fournisseur. Une réservation
restée « executing » après un crash n'est jamais rejouée automatiquement : le résultat
fournisseur peut être incertain et une nouvelle tentative pourrait dupliquer l'effet.
"""
import hashlib
import json
from typing import Any
from uuid import UUID

from psycopg import Connection


def action_fingerprint(action: dict[str, Any]) -> str:
    canonical = json.dumps(action, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def reserve_action(conn: Connection, *, approval_id: UUID, action: dict[str, Any]) -> dict[str, Any]:
    fingerprint = action_fingerprint(action)
    inserted = conn.execute(
        """
        insert into public.connector_action_executions
            (approval_id, action_fingerprint, status)
        values (%s, %s, 'executing')
        on conflict (approval_id) do nothing
        returning approval_id
        """,
        (approval_id, fingerprint),
    ).fetchone()
    conn.commit()
    if inserted:
        return {"claimed": True, "status": "executing"}

    existing = conn.execute(
        """
        select action_fingerprint, status, result, error
        from public.connector_action_executions
        where approval_id = %s
        """,
        (approval_id,),
    ).fetchone()
    if existing is None:
        raise RuntimeError("La réservation d'action n'a pas pu être relue.")
    if existing["action_fingerprint"] != fingerprint:
        return {"claimed": False, "status": "conflict", "error": "Le contenu de l'action approuvée a changé."}
    return {
        "claimed": False,
        "status": existing["status"],
        "result": existing.get("result"),
        "error": existing.get("error"),
    }


def finish_action(
    conn: Connection,
    *,
    approval_id: UUID,
    status: str,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> bool:
    if status not in {"succeeded", "failed", "unknown"}:
        raise ValueError("Statut final d'action invalide.")
    row = conn.execute(
        """
        update public.connector_action_executions
        set status = %s, result = %s::jsonb, error = %s,
            finished_at = clock_timestamp(), updated_at = clock_timestamp()
        where approval_id = %s and status = 'executing'
        returning approval_id
        """,
        (status, json.dumps(result, ensure_ascii=False) if result is not None else None, error, approval_id),
    ).fetchone()
    conn.commit()
    return row is not None
