"""Organisations, membres et rôles."""

from uuid import UUID

import psycopg
from fastapi import HTTPException
from psycopg import Connection

from app import supabase_admin
from app.access import require_capability
from app.audit import record_event
from app.auth import AuthUser
from app.permissions import Capability, Role, can_assign_role, can_manage_member
from app.schemas import MemberAdd, MemberUpdate


def create_organization(conn: Connection, actor: AuthUser, name: str) -> dict:
    row = conn.execute(
        """
        insert into public.organizations (name, created_by)
        values (%s, %s)
        returning id, name, created_at
        """,
        (name.strip(), actor.id),
    ).fetchone()
    conn.execute(
        """
        insert into public.memberships (organization_id, user_id, role, status)
        values (%s, %s, 'owner', 'active')
        """,
        (row["id"], actor.id),
    )
    record_event(conn, row["id"], actor.id, "organization.created")
    return {**row, "role": Role.OWNER.value}


def update_organization(conn: Connection, actor: AuthUser, organization_id: UUID, name: str) -> dict:
    require_capability(conn, actor, organization_id, Capability.ORG_UPDATE)
    row = conn.execute(
        "update public.organizations set name = %s where id = %s returning id, name, created_at",
        (name.strip(), organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    record_event(conn, organization_id, actor.id, "organization.updated", {"name": row["name"]})
    conn.commit()
    return row


def list_organizations(conn: Connection, actor: AuthUser) -> list[dict]:
    return conn.execute(
        """
        select o.id, o.name, o.created_at, m.role
        from public.memberships m
        join public.organizations o on o.id = m.organization_id
        where m.user_id = %s and m.status = 'active'
        order by o.created_at
        """,
        (actor.id,),
    ).fetchall()


def list_members(conn: Connection, actor: AuthUser, organization_id: UUID) -> list[dict]:
    require_capability(conn, actor, organization_id, Capability.MEMBERS_READ)
    return conn.execute(
        """
        select m.user_id, u.email, m.role, m.status, m.created_at
        from public.memberships m
        join auth.users u on u.id = m.user_id
        where m.organization_id = %s
        order by m.created_at
        """,
        (organization_id,),
    ).fetchall()


def add_member(conn: Connection, actor: AuthUser, organization_id: UUID, data: MemberAdd) -> dict:
    membership = require_capability(conn, actor, organization_id, Capability.MEMBERS_MANAGE)
    if not can_assign_role(membership.role, data.role):
        raise HTTPException(status_code=403, detail="Seul un propriétaire peut attribuer le rôle propriétaire")
    email = data.email.strip().lower()
    target = conn.execute("select id from auth.users where lower(email) = %s", (email,)).fetchone()

    if target is not None:
        user_id = target["id"]
        status = "active"
    else:
        # Rien à valider avant cet appel réseau : on ferme simplement la lecture en
        # cours avant de joindre Supabase, par cohérence avec le reste de l'application
        # (jamais d'appel externe pendant une transaction ouverte, voir orchestrator/graph.py).
        conn.commit()
        try:
            user_id = supabase_admin.invite_user_by_email(email)
        except supabase_admin.UserAlreadyExists:
            # Course rare : le compte a été créé entre notre lecture et l'appel d'invitation.
            target = conn.execute("select id from auth.users where lower(email) = %s", (email,)).fetchone()
            if target is None:
                raise HTTPException(status_code=502, detail="Compte introuvable après l'invitation.")
            user_id = target["id"]
            status = "active"
        else:
            status = "invited"

    row = conn.execute(
        """
        insert into public.memberships (organization_id, user_id, role, status)
        values (%s, %s, %s, %s)
        on conflict (organization_id, user_id) do nothing
        returning user_id, role, status
        """,
        (organization_id, user_id, data.role.value, status),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail="Cet utilisateur est déjà membre de l'organisation")
    record_event(
        conn,
        organization_id,
        actor.id,
        "membership.invited" if status == "invited" else "membership.added",
        {"user_id": str(user_id), "role": data.role.value},
    )
    conn.commit()
    row["email"] = email
    return row


def update_member(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    target_user_id: UUID,
    data: MemberUpdate,
) -> dict:
    actor_membership = require_capability(conn, actor, organization_id, Capability.MEMBERS_MANAGE)
    current = conn.execute(
        """
        select user_id, role, status
        from public.memberships
        where organization_id = %s and user_id = %s
        for update
        """,
        (organization_id, target_user_id),
    ).fetchone()
    if current is None:
        raise HTTPException(status_code=404, detail="Membre introuvable")

    current_role = Role(current["role"])
    if not can_manage_member(actor_membership.role, current_role):
        raise HTTPException(status_code=403, detail="Un administrateur ne peut pas modifier un propriétaire")
    if data.role is not None and not can_assign_role(actor_membership.role, data.role):
        raise HTTPException(status_code=403, detail="Seul un propriétaire peut attribuer le rôle propriétaire")

    new_role = data.role or current_role
    new_status = data.status or current["status"]

    # Ne pas laisser de travail actif attribué à un membre qui perd son accès.
    # Les éléments terminés conservent leur attribution historique.
    if current["status"] == "active" and new_status != "active":
        workload = conn.execute(
            """
            select
              exists(
                select 1 from public.missions
                where organization_id = %s and responsible_user_id = %s
                  and status not in ('completed', 'failed', 'cancelled')
              ) as responsible_for_active_missions,
              exists(
                select 1 from public.tasks
                where organization_id = %s and assigned_to = %s
                  and status not in ('completed', 'failed', 'cancelled')
              ) as assigned_active_tasks
            """,
            (organization_id, target_user_id, organization_id, target_user_id),
        ).fetchone()
        if workload["responsible_for_active_missions"] or workload["assigned_active_tasks"]:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Réaffectez d'abord les missions et tâches encore actives de ce membre "
                    "à une personne active avant de le suspendre ou désactiver."
                ),
            )

    try:
        row = conn.execute(
            """
            update public.memberships
            set role = %s, status = %s
            where organization_id = %s and user_id = %s
            returning user_id, role, status
            """,
            (new_role.value, new_status, organization_id, target_user_id),
        ).fetchone()
    except psycopg.errors.CheckViolation as exc:
        raise HTTPException(status_code=409, detail=exc.diag.message_primary or "Modification refusée") from exc

    record_event(
        conn,
        organization_id,
        actor.id,
        "membership.updated",
        {
            "user_id": str(target_user_id),
            "from": {"role": current_role.value, "status": current["status"]},
            "to": {"role": new_role.value, "status": new_status},
        },
    )
    return row
