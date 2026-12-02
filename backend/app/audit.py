"""Journal d'audit.

Règle : ne jamais y écrire de secret, de jeton, de contenu de message ni de sortie
d'agent. On enregistre des identifiants, des statuts et des types d'événements.
"""

from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.access import require_capability
from app.auth import AuthUser
from app.permissions import Capability


def record_event(
    conn: Connection,
    organization_id: UUID,
    actor_id: UUID | None,
    event_type: str,
    payload: dict | None = None,
) -> None:
    conn.execute(
        """
        insert into public.audit_logs (organization_id, actor_id, event_type, payload)
        values (%s, %s, %s, %s)
        """,
        (organization_id, actor_id, event_type, Jsonb(payload or {})),
    )


def list_events(conn: Connection, actor: AuthUser, organization_id: UUID, limit: int) -> list[dict]:
    require_capability(conn, actor, organization_id, Capability.AUDIT_READ)
    return conn.execute(
        """
        select id, actor_id, event_type, payload, created_at
        from public.audit_logs
        where organization_id = %s
        order by created_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()
