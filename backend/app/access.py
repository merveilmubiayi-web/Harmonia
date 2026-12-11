"""Résolution de l'appartenance à une organisation, vérifiée côté serveur."""

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection

from app.auth import AuthUser
from app.permissions import Capability, Role, has_capability


@dataclass(frozen=True)
class Membership:
    organization_id: UUID
    user_id: UUID
    role: Role


def get_active_membership(conn: Connection, user_id: UUID, organization_id: UUID) -> Membership | None:
    row = conn.execute(
        """
        select organization_id, user_id, role, status
        from public.memberships
        where organization_id = %s and user_id = %s
        """,
        (organization_id, user_id),
    ).fetchone()
    if row is None or row["status"] not in {"active", "invited"}:
        # Fail closed: an unknown, removed, or otherwise non-active state must
        # never be treated as an organization membership.
        return None
    if row["status"] == "invited":
        # Importé ici, pas en tête de fichier : audit.py importe déjà require_capability
        # depuis ce module, un import en tête créerait un cycle.
        from app.audit import record_event

        # Cette personne vient de s'authentifier avec un JWT valide pour CE compte : son
        # adresse est donc confirmée côté Supabase, ce qui vaut acceptation de
        # l'invitation. Pas de verrouillage ici : une double promotion concurrente est
        # inoffensive (au pire un événement d'audit en double).
        conn.execute(
            "update public.memberships set status = 'active' where organization_id = %s and user_id = %s",
            (organization_id, user_id),
        )
        record_event(conn, organization_id, user_id, "membership.invitation_accepted", {"user_id": str(user_id)})
        conn.commit()
    return Membership(organization_id=row["organization_id"], user_id=row["user_id"], role=Role(row["role"]))


def require_capability(
    conn: Connection,
    user: AuthUser,
    organization_id: UUID,
    capability: Capability,
) -> Membership:
    membership = get_active_membership(conn, user.id, organization_id)
    if membership is None:
        # 404 et non 403 : on ne révèle pas l'existence d'une organisation étrangère.
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    if not has_capability(membership.role, capability):
        raise HTTPException(status_code=403, detail="Permission insuffisante")
    return membership
