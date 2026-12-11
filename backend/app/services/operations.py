"""Pilotage opérationnel : responsables, affectations et blocages."""
from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection

from app.access import get_active_membership, require_capability
from app.audit import record_event
from app.auth import AuthUser
from app.permissions import Capability
from app.schemas import TaskManagementUpdate


def get_operations(conn: Connection, actor: AuthUser, organization_id: UUID) -> dict:
    require_capability(conn, actor, organization_id, Capability.MISSION_READ)

    members = conn.execute(
        """
        select mb.user_id, coalesce(nullif(p.display_name, ''), u.email) as display_name,
               u.email, mb.role
        from public.memberships mb
        join auth.users u on u.id=mb.user_id
        left join public.profiles p on p.id=mb.user_id
        where mb.organization_id=%s and mb.status='active'
        order by display_name
        """,
        (organization_id,),
    ).fetchall()

    workload = conn.execute(
        """
        select mb.user_id,
               count(t.id) filter (where t.status in ('queued','running','waiting_approval'))::integer as assigned_task_count,
               count(t.id) filter (where t.due_at < now()
                 and t.status not in ('completed','failed','cancelled'))::integer as overdue_task_count,
               count(t.id) filter (where t.blocked_at is not null
                 and t.status not in ('completed','failed','cancelled'))::integer as blocked_task_count,
               (select count(*)::integer from public.missions m
                where m.organization_id=mb.organization_id
                  and m.responsible_user_id=mb.user_id
                  and m.status not in ('completed','failed','cancelled')) as responsible_mission_count
        from public.memberships mb
        left join public.tasks t on t.organization_id=mb.organization_id
          and t.assigned_to=mb.user_id
        where mb.organization_id=%s and mb.status='active'
        group by mb.user_id, mb.organization_id
        """,
        (organization_id,),
    ).fetchall()
    workload_by_user = {row["user_id"]: row for row in workload}
    team = [
        {
            **member,
            "assigned_task_count": workload_by_user.get(member["user_id"], {}).get("assigned_task_count", 0),
            "overdue_task_count": workload_by_user.get(member["user_id"], {}).get("overdue_task_count", 0),
            "blocked_task_count": workload_by_user.get(member["user_id"], {}).get("blocked_task_count", 0),
            "responsible_mission_count": workload_by_user.get(member["user_id"], {}).get("responsible_mission_count", 0),
        }
        for member in members
    ]

    missions = conn.execute(
        """
        select m.id, m.title, m.status, m.responsible_user_id,
               coalesce(nullif(p.display_name, ''), u.email) as responsible_name,
               count(t.id)::integer as task_count
        from public.missions m
        join auth.users u on u.id=m.responsible_user_id
        left join public.profiles p on p.id=u.id
        left join public.tasks t on t.mission_id=m.id and t.organization_id=m.organization_id
        where m.organization_id=%s and m.status not in ('completed','failed','cancelled')
        group by m.id, u.email, p.display_name
        order by m.updated_at desc
        limit 50
        """,
        (organization_id,),
    ).fetchall()

    tasks = conn.execute(
        """
        select t.id, t.mission_id, m.title as mission_title, t.title, t.agent_key,
               t.status, t.priority, t.due_at, t.assigned_to,
               coalesce(nullif(p.display_name, ''), u.email) as assigned_name,
               t.blocked_reason, t.blocked_at, t.updated_at
        from public.tasks t
        join public.missions m on m.id=t.mission_id and m.organization_id=t.organization_id
        left join auth.users u on u.id=t.assigned_to
        left join public.profiles p on p.id=u.id
        where t.organization_id=%s
          and t.status not in ('completed','failed','cancelled')
        order by (t.blocked_at is not null) desc,
          t.due_at asc nulls last,
          case t.priority when 'urgent' then 0 when 'high' then 1 when 'normal' then 2 else 3 end,
          t.updated_at desc
        limit 100
        """,
        (organization_id,),
    ).fetchall()

    return {"team": team, "missions": missions, "tasks": tasks}


def update_mission_responsible(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    mission_id: UUID,
    responsible_user_id: UUID,
) -> dict:
    require_capability(conn, actor, organization_id, Capability.OPERATIONS_MANAGE)
    if get_active_membership(conn, responsible_user_id, organization_id) is None:
        raise HTTPException(status_code=422, detail="Le responsable doit être un membre actif de cette organisation.")
    row = conn.execute(
        """
        update public.missions
        set responsible_user_id=%s, updated_at=clock_timestamp()
        where id=%s and organization_id=%s
        returning id, title, status, responsible_user_id, updated_at
        """,
        (responsible_user_id, mission_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mission introuvable.")
    record_event(conn, organization_id, actor.id, "mission.responsible_changed", {
        "mission_id": str(mission_id), "responsible_user_id": str(responsible_user_id)
    })
    conn.commit()
    return row


def update_task_management(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    task_id: UUID,
    payload: TaskManagementUpdate,
) -> dict:
    require_capability(conn, actor, organization_id, Capability.OPERATIONS_MANAGE)
    fields = payload.model_fields_set
    if not fields:
        raise HTTPException(status_code=422, detail="Aucun changement de gestion fourni.")
    if "priority" in fields and payload.priority is None:
        raise HTTPException(status_code=422, detail="La priorité ne peut pas être vide.")
    if "assigned_to" in fields and payload.assigned_to is not None:
        if get_active_membership(conn, payload.assigned_to, organization_id) is None:
            raise HTTPException(status_code=422, detail="Le responsable doit être un membre actif de cette organisation.")
    if "due_at" in fields and payload.due_at is not None and payload.due_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="L'échéance doit inclure un fuseau horaire.")

    assignments: list[str] = []
    values: list[object] = []
    if "assigned_to" in fields:
        assignments.append("assigned_to=%s")
        values.append(payload.assigned_to)
    if "priority" in fields:
        assignments.append("priority=%s")
        values.append(payload.priority)
    if "due_at" in fields:
        assignments.append("due_at=%s")
        values.append(payload.due_at)
    if "blocked_reason" in fields:
        reason = payload.blocked_reason.strip() if payload.blocked_reason else None
        assignments.extend([
            "blocked_reason=%s",
            "blocked_at=case when %s::text is null then null else coalesce(blocked_at, clock_timestamp()) end",
        ])
        values.extend([reason, reason])

    values.extend([task_id, organization_id])
    row = conn.execute(
        f"""
        update public.tasks
        set {', '.join(assignments)}, updated_at=clock_timestamp()
        where id=%s and organization_id=%s
        returning id, mission_id, title, status, assigned_to, priority, due_at,
                  blocked_reason, blocked_at, updated_at
        """,
        values,
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Tâche introuvable.")
    if "blocked_reason" in fields and row["blocked_at"] is not None and row["status"] not in {"completed", "failed", "cancelled"}:
        conn.execute(
            """
            update public.missions
            set status='paused', updated_at=clock_timestamp()
            where id=%s and organization_id=%s and status in ('queued','running','waiting_approval')
            """,
            (row["mission_id"], organization_id),
        )
        record_event(
            conn, organization_id, actor.id, "mission.paused_for_task_blocker",
            {"mission_id": str(row["mission_id"]), "task_id": str(task_id)},
        )

    payload_audit = {"task_id": str(task_id), "changed_fields": sorted(fields)}
    if "assigned_to" in fields:
        payload_audit["assigned_to"] = str(payload.assigned_to) if payload.assigned_to else None
    if "priority" in fields:
        payload_audit["priority"] = payload.priority
    if "blocked_reason" in fields:
        payload_audit["blocked"] = bool(row["blocked_at"])
    record_event(conn, organization_id, actor.id, "task.management_updated", payload_audit)
    conn.commit()
    return row
