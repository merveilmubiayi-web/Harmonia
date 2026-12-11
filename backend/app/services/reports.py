"""Rapports hebdomadaires et mensuels basés sur les données opérationnelles."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from psycopg import Connection

from app.access import require_capability
from app.auth import AuthUser
from app.permissions import Capability, has_capability


def _safe_member_label(value: str | None, index: int) -> str:
    if not value or "@" in value:
        return f"Membre {index + 1}"
    return value


def _recommendations(metrics: dict, overdue: list, blocked: list) -> list[dict]:
    recommendations: list[dict] = []
    if metrics["overdue_tasks"] > 0:
        recommendations.append({
            "priority": "high",
            "title": "Traiter les tâches en retard",
            "description": f"{metrics['overdue_tasks']} tâche(s) ont dépassé leur échéance. Réexaminer les priorités et réaffecter les tâches si nécessaire.",
            "evidence": [row["title"] for row in overdue[:3]],
        })
    if metrics["blocked_tasks"] > 0:
        recommendations.append({
            "priority": "high",
            "title": "Lever les blocages opérationnels",
            "description": f"{metrics['blocked_tasks']} tâche(s) sont signalées comme bloquées. Examiner les motifs et reprendre les missions après résolution.",
            "evidence": [row["title"] for row in blocked[:3]],
        })
    if metrics["pending_approvals"] > 0:
        recommendations.append({
            "priority": "medium",
            "title": "Réduire l'attente des validations",
            "description": f"{metrics['pending_approvals']} décision(s) attendent un approbateur. Les traiter évitera de retarder les missions.",
            "evidence": [],
        })
    if metrics["tasks_failed"] > 0:
        recommendations.append({
            "priority": "medium",
            "title": "Analyser les tâches en échec",
            "description": f"{metrics['tasks_failed']} tâche(s) sont passées en échec sur la période. Examiner les causes avant de relancer.",
            "evidence": [],
        })
    if metrics["missions_failed"] > 0:
        recommendations.append({
            "priority": "medium",
            "title": "Revoir les missions en échec",
            "description": f"{metrics['missions_failed']} mission(s) ont échoué sur la période. Vérifier les dépendances et les blocages avant une nouvelle tentative.",
            "evidence": [],
        })
    if not recommendations:
        recommendations.append({
            "priority": "low",
            "title": "Maintenir le suivi régulier",
            "description": "Aucun retard, blocage ou validation en attente n'a été détecté dans les données actuelles. Continuer à suivre les échéances et la charge de l'équipe.",
            "evidence": [],
        })
    return recommendations


def get_management_report(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    period: str,
) -> dict:
    if period not in {"week", "month"}:
        raise ValueError("La période doit être 'week' ou 'month'.")
    membership = require_capability(conn, actor, organization_id, Capability.MISSION_READ)

    generated_at = datetime.now(timezone.utc)
    period_start = generated_at - timedelta(days=7 if period == "week" else 30)

    mission_metrics = conn.execute(
        """
        select
          count(*) filter (where created_at >= %s)::integer as missions_created,
          count(*) filter (where status='completed' and updated_at >= %s)::integer as missions_completed,
          count(*) filter (where status='failed' and updated_at >= %s)::integer as missions_failed
        from public.missions
        where organization_id=%s
        """,
        (period_start, period_start, period_start, organization_id),
    ).fetchone()

    task_metrics = conn.execute(
        """
        select
          count(*) filter (where created_at >= %s)::integer as tasks_created,
          count(*) filter (where status='completed' and updated_at >= %s)::integer as tasks_completed,
          count(*) filter (where status='failed' and updated_at >= %s)::integer as tasks_failed,
          count(*) filter (where status in ('queued','running','waiting_approval'))::integer as open_tasks,
          count(*) filter (where due_at < %s
            and status not in ('completed','failed','cancelled'))::integer as overdue_tasks,
          count(*) filter (where blocked_at is not null
            and status not in ('completed','failed','cancelled'))::integer as blocked_tasks
        from public.tasks
        where organization_id=%s
        """,
        (period_start, period_start, period_start, generated_at, organization_id),
    ).fetchone()
    pending_approvals = conn.execute(
        "select count(*)::integer as total from public.approvals where organization_id=%s and status='pending'",
        (organization_id,),
    ).fetchone()["total"]

    completed_or_failed = task_metrics["tasks_completed"] + task_metrics["tasks_failed"]
    metrics = {
        **mission_metrics,
        **task_metrics,
        "pending_approvals": pending_approvals,
        "task_resolution_rate_pct": round(task_metrics["tasks_completed"] * 100 / completed_or_failed, 1)
        if completed_or_failed else None,
    }

    overdue_tasks = conn.execute(
        """
        select t.title, m.title as mission_title, t.priority, t.due_at
        from public.tasks t join public.missions m
          on m.id=t.mission_id and m.organization_id=t.organization_id
        where t.organization_id=%s and t.due_at < %s
          and t.status not in ('completed','failed','cancelled')
        order by t.due_at asc limit 10
        """,
        (organization_id, generated_at),
    ).fetchall()
    blocked_tasks = conn.execute(
        """
        select t.title, m.title as mission_title, t.blocked_reason
        from public.tasks t join public.missions m
          on m.id=t.mission_id and m.organization_id=t.organization_id
        where t.organization_id=%s and t.blocked_at is not null
          and t.status not in ('completed','failed','cancelled')
        order by t.blocked_at asc limit 10
        """,
        (organization_id,),
    ).fetchall()

    by_agent = conn.execute(
        """
        select agent_key,
          count(*) filter (where created_at >= %s)::integer as created,
          count(*) filter (where status='completed' and updated_at >= %s)::integer as completed,
          count(*) filter (where status='failed' and updated_at >= %s)::integer as failed,
          count(*) filter (where status in ('queued','running','waiting_approval'))::integer as active,
          count(*) filter (where due_at < %s
            and status not in ('completed','failed','cancelled'))::integer as overdue,
          count(*) filter (where blocked_at is not null
            and status not in ('completed','failed','cancelled'))::integer as blocked
        from public.tasks
        where organization_id=%s
        group by agent_key
        order by completed desc, active desc, agent_key
        """,
        (period_start, period_start, period_start, generated_at, organization_id),
    ).fetchall()

    by_member = conn.execute(
        """
        select mb.user_id,
          coalesce(nullif(p.display_name, ''), u.email) as display_name,
          mb.role,
          count(t.id) filter (where t.status in ('queued','running','waiting_approval'))::integer as active_tasks,
          count(t.id) filter (where t.status='completed' and t.updated_at >= %s)::integer as completed_tasks,
          count(t.id) filter (where t.due_at < %s
            and t.status not in ('completed','failed','cancelled'))::integer as overdue_tasks,
          count(t.id) filter (where t.blocked_at is not null
            and t.status not in ('completed','failed','cancelled'))::integer as blocked_tasks
        from public.memberships mb
        join auth.users u on u.id=mb.user_id
        left join public.profiles p on p.id=mb.user_id
        left join public.tasks t on t.organization_id=mb.organization_id
          and t.assigned_to=mb.user_id
        where mb.organization_id=%s and mb.status='active'
        group by mb.user_id, u.email, p.display_name, mb.role
        order by completed_tasks desc, active_tasks desc, display_name
        """,
        (period_start, generated_at, organization_id),
    ).fetchall()
    safe_team = [
        {
            "display_name": _safe_member_label(row["display_name"], index),
            "role": row["role"],
            "active_tasks": row["active_tasks"],
            "completed_tasks": row["completed_tasks"],
            "overdue_tasks": row["overdue_tasks"],
            "blocked_tasks": row["blocked_tasks"],
        }
        for index, row in enumerate(by_member)
    ]

    recent_missions = conn.execute(
        """
        select m.id, m.title, m.status,
          count(t.id)::integer as task_count,
          count(t.id) filter (where t.status='completed')::integer as completed_task_count,
          m.updated_at
        from public.missions m
        left join public.tasks t on t.mission_id=m.id and t.organization_id=m.organization_id
        where m.organization_id=%s and (m.created_at >= %s or m.updated_at >= %s)
        group by m.id
        order by m.updated_at desc limit 10
        """,
        (organization_id, period_start, period_start),
    ).fetchall()

    if has_capability(membership.role, Capability.AUDIT_READ):
        activity_rows = conn.execute(
            """
            select event_type, created_at
            from public.audit_logs
            where organization_id=%s and created_at >= %s
            order by created_at desc limit 12
            """,
            (organization_id, period_start),
        ).fetchall()
        activity = [{"type": row["event_type"], "created_at": row["created_at"]} for row in activity_rows]
    else:
        activity_rows = conn.execute(
            """
            select title, status, updated_at
            from public.tasks
            where organization_id=%s and updated_at >= %s
            order by updated_at desc limit 12
            """,
            (organization_id, period_start),
        ).fetchall()
        activity = [
            {"type": f"Tâche mise à jour : {row['title']} ({row['status']})", "created_at": row["updated_at"]}
            for row in activity_rows
        ]

    return {
        "period": {
            "type": period,
            "label": "7 derniers jours" if period == "week" else "30 derniers jours",
            "from": period_start,
            "to": generated_at,
            "generated_at": generated_at,
        },
        "metrics": metrics,
        "by_agent": by_agent,
        "by_member": safe_team,
        "recent_missions": recent_missions,
        "overdue_tasks": overdue_tasks,
        "blocked_tasks": blocked_tasks,
        "activity": activity,
        "recommendations": _recommendations(metrics, overdue_tasks, blocked_tasks),
    }
