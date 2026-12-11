"""Données agrégées du tableau de bord de management."""
from uuid import UUID

from psycopg import Connection

from app.access import require_capability
from app.auth import AuthUser
from app.permissions import Capability, has_capability


def get_dashboard(conn: Connection, actor: AuthUser, organization_id: UUID) -> dict:
    membership = require_capability(conn, actor, organization_id, Capability.MISSION_READ)

    metrics = conn.execute(
        """
        select
          (select count(*) from public.missions
           where organization_id=%s and status in ('queued','running')) as active_missions,
          (select count(*) from public.missions
           where organization_id=%s and status='waiting_approval') as waiting_approval_missions,
          (select count(*) from public.missions
           where organization_id=%s and status in ('paused','failed')) as blocked_missions,
          (select count(*) from public.tasks
           where organization_id=%s and blocked_at is not null
             and status not in ('completed','failed','cancelled')) as blocked_tasks,
          (select count(*) from public.missions
           where organization_id=%s and status='completed'
             and updated_at >= now() - interval '30 days') as completed_missions_30d,
          (select count(*) from public.tasks
           where organization_id=%s and status in ('queued','running','waiting_approval')) as open_tasks,
          (select count(*) from public.tasks
           where organization_id=%s and due_at < now()
             and status not in ('completed','failed','cancelled')) as overdue_tasks,
          (select count(*) from public.tasks
           where organization_id=%s and due_at >= now()
             and due_at < now() + interval '7 days'
             and status not in ('completed','failed','cancelled')) as due_soon_tasks,
          (select count(*) from public.approvals
           where organization_id=%s and status='pending') as pending_approvals
        """,
        (organization_id,) * 9,
    ).fetchone()

    recent_missions = conn.execute(
        """
        select m.id, m.title, m.status, m.created_at, m.updated_at,
               count(t.id)::integer as task_count,
               count(t.id) filter (where t.status='completed')::integer as completed_task_count
        from public.missions m
        left join public.tasks t on t.mission_id=m.id and t.organization_id=m.organization_id
        where m.organization_id=%s
        group by m.id
        order by m.updated_at desc, m.created_at desc
        limit 8
        """,
        (organization_id,),
    ).fetchall()

    attention_missions = conn.execute(
        """
        select m.id, m.title, m.status, m.updated_at,
               count(a.id)::integer as pending_approval_count
        from public.missions m
        left join public.tasks t on t.mission_id=m.id
        left join public.approvals a on a.task_id=t.id and a.status='pending'
        where m.organization_id=%s and m.status in ('waiting_approval','paused','failed')
        group by m.id
        order by case m.status
          when 'waiting_approval' then 0 when 'failed' then 1 else 2 end,
          m.updated_at desc
        limit 8
        """,
        (organization_id,),
    ).fetchall()

    upcoming_tasks = conn.execute(
        """
        select t.id, t.mission_id, m.title as mission_title, t.title,
               t.agent_key, t.status, t.priority, t.due_at
        from public.tasks t
        join public.missions m on m.id=t.mission_id and m.organization_id=t.organization_id
        where t.organization_id=%s and t.due_at is not null
          and t.due_at < now() + interval '7 days'
          and t.status not in ('completed','failed','cancelled')
        order by t.due_at asc,
          case t.priority when 'urgent' then 0 when 'high' then 1 when 'normal' then 2 else 3 end
        limit 10
        """,
        (organization_id,),
    ).fetchall()

    if has_capability(membership.role, Capability.AUDIT_READ):
        rows = conn.execute(
            """
            select id, event_type, payload, created_at
            from public.audit_logs
            where organization_id=%s
            order by created_at desc
            limit 8
            """,
            (organization_id,),
        ).fetchall()
        recent_activity = [
            {
                "id": row["id"],
                "kind": "audit",
                "event_type": row["event_type"],
                "payload": row["payload"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
    else:
        rows = conn.execute(
            """
            select t.id, t.title, t.agent_key, t.status, t.updated_at,
                   m.id as mission_id, m.title as mission_title
            from public.tasks t
            join public.missions m on m.id=t.mission_id and m.organization_id=t.organization_id
            where t.organization_id=%s
            order by t.updated_at desc
            limit 8
            """,
            (organization_id,),
        ).fetchall()
        recent_activity = [
            {
                "id": row["id"],
                "kind": "task",
                "title": row["title"],
                "agent_key": row["agent_key"],
                "status": row["status"],
                "mission_id": row["mission_id"],
                "mission_title": row["mission_title"],
                "created_at": row["updated_at"],
            }
            for row in rows
        ]

    return {
        "metrics": metrics,
        "recent_missions": recent_missions,
        "attention_missions": attention_missions,
        "upcoming_tasks": upcoming_tasks,
        "recent_activity": recent_activity,
    }
