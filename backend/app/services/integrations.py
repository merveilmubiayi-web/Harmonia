"""Connecteurs (intégrations) d'une organisation.

Cette version gère le CADRE : enregistrer qu'un connecteur existe, son statut, et une
RÉFÉRENCE vers son secret (jamais le secret lui-même — voir app/schemas.py et le README).
Aucun connecteur n'exécute encore d'action réelle : les agents (app/agents/specialists.py)
ne consultent aucune des intégrations listées ici pour l'instant.
"""

from uuid import UUID

import psycopg
from fastapi import HTTPException
from psycopg import Connection

from app.access import require_capability
from app.audit import record_event
from app.auth import AuthUser
from app.permissions import Capability
from app.schemas import IntegrationCreate, IntegrationUpdate


def list_integrations(conn: Connection, actor: AuthUser, organization_id: UUID) -> list[dict]:
    require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_READ)
    return conn.execute(
        """
        select id, provider, status, secret_reference, created_at, updated_at
        from public.integrations
        where organization_id = %s
        order by created_at
        """,
        (organization_id,),
    ).fetchall()


def create_integration(conn: Connection, actor: AuthUser, organization_id: UUID, data: IntegrationCreate) -> dict:
    require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_MANAGE)
    secret_reference = (data.secret_reference or "").strip() or None
    try:
        row = conn.execute(
            """
            insert into public.integrations (organization_id, provider, status, secret_reference, created_by)
            values (%s, %s, %s, %s, %s)
            returning id, provider, status, secret_reference, created_at, updated_at
            """,
            (organization_id, data.provider.strip(), data.status, secret_reference, actor.id),
        ).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(
            status_code=409, detail="Ce connecteur est déjà enregistré pour cette organisation."
        ) from exc
    record_event(
        conn, organization_id, actor.id, "integration.created",
        {"provider": row["provider"], "status": row["status"]},
    )
    conn.commit()
    return row


def update_integration(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    integration_id: UUID,
    data: IntegrationUpdate,
) -> dict:
    require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_MANAGE)
    current = conn.execute(
        """
        select id, provider, status, secret_reference
        from public.integrations
        where id = %s and organization_id = %s
        """,
        (integration_id, organization_id),
    ).fetchone()
    if current is None:
        raise HTTPException(status_code=404, detail="Connecteur introuvable")

    new_status = data.status if data.status is not None else current["status"]
    if data.secret_reference is not None:
        new_secret = data.secret_reference.strip() or None
    else:
        new_secret = current["secret_reference"]

    row = conn.execute(
        """
        update public.integrations
        set status = %s, secret_reference = %s
        where id = %s
        returning id, provider, status, secret_reference, created_at, updated_at
        """,
        (new_status, new_secret, integration_id),
    ).fetchone()
    record_event(
        conn, organization_id, actor.id, "integration.updated",
        {"provider": current["provider"], "status": new_status},
    )
    conn.commit()
    return row


def delete_integration(conn: Connection, actor: AuthUser, organization_id: UUID, integration_id: UUID) -> None:
    require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_MANAGE)
    deleted = conn.execute(
        "delete from public.integrations where id = %s and organization_id = %s returning provider",
        (integration_id, organization_id),
    ).fetchone()
    if deleted is None:
        raise HTTPException(status_code=404, detail="Connecteur introuvable")
    record_event(conn, organization_id, actor.id, "integration.deleted", {"provider": deleted["provider"]})
    conn.commit()
