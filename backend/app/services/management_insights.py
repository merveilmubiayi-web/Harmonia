"""Contexte de management vérifié à injecter dans les analyses d'ATLAS."""
import re
import unicodedata
from datetime import datetime, timezone
from uuid import UUID

from psycopg import Connection

from app.auth import AuthUser
from app.services.dashboard import get_dashboard
from app.services.operations import get_operations


MANAGEMENT_PHRASES = (
    "bilan de l entreprise", "etat de l entreprise", "etat des missions",
    "missions en retard", "taches en retard", "missions actives", "missions en cours",
    "taches en cours", "taches ouvertes", "missions terminees", "taches terminees",
    "en retard", "retard", "echeance", "echeances",
    "activite de l entreprise", "activite de l equipe", "activites recentes",
    "performance de l entreprise", "performance de l equipe", "kpi", "indicateur", "indicateurs", "chiffre d affaires",
    "rentabilite", "budget", "depenses", "couts", "marge", "revenus",
    "charge de travail", "charge de l equipe", "blocage", "bloque",
    "validation en attente", "validations en attente", "validations sont encore en attente",
    "avancement", "rapport d activite", "synthese de l entreprise",
    "synthese de l activite", "progression", "pilotage", "tableau de bord",
    "comment se porte l entreprise",
)


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", ascii_text).strip()


def is_management_question(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in MANAGEMENT_PHRASES)


def _safe_member_label(value: str | None, index: int) -> str:
    if not value or "@" in value:
        return f"Membre {index + 1}"
    return value


def get_management_context(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    *,
    exclude_mission_id: UUID | None = None,
) -> dict:
    """Construit un instantané compact et tenant-scoped, sans données de conversation."""
    dashboard = get_dashboard(conn, actor, organization_id)
    operations = get_operations(conn, actor, organization_id)

    trend_sql = """
        select
          count(*) filter (where created_at >= now() - interval '30 days')::integer as tasks_created_30d,
          count(*) filter (where status='completed'
            and updated_at >= now() - interval '30 days')::integer as completed_tasks_30d,
          count(*) filter (where status='failed'
            and updated_at >= now() - interval '30 days')::integer as failed_tasks_30d
        from public.tasks
        where organization_id=%s
    """
    trend_params: list[object] = [organization_id]
    metrics = dict(dashboard["metrics"])
    recent_missions = dashboard["recent_missions"]
    attention_missions = dashboard["attention_missions"]
    upcoming_tasks = dashboard["upcoming_tasks"]
    recent_activity = dashboard["recent_activity"]
    team = operations["team"]
    active_tasks = operations["tasks"]
    missions = operations["missions"]

    if exclude_mission_id is not None:
        # Lors d'une reprise (notamment depuis la file), la mission d'analyse existe
        # déjà. On l'exclut pour qu'ATLAS ne la compte pas dans son propre bilan.
        mission = conn.execute(
            """
            select responsible_user_id, status,
                   (status='completed' and updated_at >= now() - interval '30 days') as completed_recently
            from public.missions
            where id=%s and organization_id=%s
            """,
            (exclude_mission_id, organization_id),
        ).fetchone()
        excluded = conn.execute(
            """
            select
              count(*) filter (where status in ('queued','running','waiting_approval'))::integer as open_tasks,
              count(*) filter (where due_at < now()
                and status not in ('completed','failed','cancelled'))::integer as overdue_tasks,
              count(*) filter (where due_at >= now()
                and due_at < now() + interval '7 days'
                and status not in ('completed','failed','cancelled'))::integer as due_soon_tasks,
              count(*) filter (where blocked_at is not null
                and status not in ('completed','failed','cancelled'))::integer as blocked_tasks,
              count(*) filter (where created_at >= now() - interval '30 days')::integer as tasks_created_30d,
              count(*) filter (where status='completed'
                and updated_at >= now() - interval '30 days')::integer as completed_tasks_30d,
              count(*) filter (where status='failed'
                and updated_at >= now() - interval '30 days')::integer as failed_tasks_30d
            from public.tasks
            where organization_id=%s and mission_id=%s
            """,
            (organization_id, exclude_mission_id),
        ).fetchone()
        pending_for_mission = conn.execute(
            """
            select count(*)::integer as pending_approvals
            from public.approvals a
            join public.tasks t on t.id=a.task_id
            where a.organization_id=%s and t.mission_id=%s and a.status='pending'
            """,
            (organization_id, exclude_mission_id),
        ).fetchone()["pending_approvals"]
        if mission:
            mission_status = mission["status"]
            if mission_status in {"queued", "running"}:
                metrics["active_missions"] = max(0, metrics["active_missions"] - 1)
            elif mission_status == "waiting_approval":
                metrics["waiting_approval_missions"] = max(0, metrics["waiting_approval_missions"] - 1)
            elif mission_status in {"paused", "failed"}:
                metrics["blocked_missions"] = max(0, metrics["blocked_missions"] - 1)
            if mission["completed_recently"]:
                metrics["completed_missions_30d"] = max(0, metrics["completed_missions_30d"] - 1)
        for key in (
            "open_tasks", "overdue_tasks", "due_soon_tasks", "blocked_tasks",
        ):
            metrics[key] = max(0, metrics[key] - excluded[key])
        metrics["pending_approvals"] = max(0, metrics["pending_approvals"] - pending_for_mission)
        trend_sql += " and mission_id <> %s"
        trend_params.append(exclude_mission_id)
        recent_missions = [row for row in recent_missions if row["id"] != exclude_mission_id]
        attention_missions = [row for row in attention_missions if row["id"] != exclude_mission_id]
        upcoming_tasks = [row for row in upcoming_tasks if row["mission_id"] != exclude_mission_id]
        active_tasks = [row for row in active_tasks if row["mission_id"] != exclude_mission_id]
        missions = [row for row in missions if row["id"] != exclude_mission_id]
        recent_activity = [
            row for row in recent_activity
            if str(row.get("mission_id") or (row.get("payload") or {}).get("mission_id") or "")
            != str(exclude_mission_id)
        ]

        assigned_counts = conn.execute(
            """
            select assigned_to,
              count(*) filter (where status in ('queued','running','waiting_approval'))::integer as assigned_task_count,
              count(*) filter (where due_at < now()
                and status not in ('completed','failed','cancelled'))::integer as overdue_task_count,
              count(*) filter (where blocked_at is not null
                and status not in ('completed','failed','cancelled'))::integer as blocked_task_count
            from public.tasks
            where organization_id=%s and mission_id=%s and assigned_to is not null
            group by assigned_to
            """,
            (organization_id, exclude_mission_id),
        ).fetchall()
        assigned_by_user = {row["assigned_to"]: row for row in assigned_counts}
        responsible_id = mission["responsible_user_id"] if mission else None
        for member in team:
            excluded_member = assigned_by_user.get(member["user_id"])
            if excluded_member:
                for key in ("assigned_task_count", "overdue_task_count", "blocked_task_count"):
                    member[key] = max(0, member[key] - excluded_member[key])
            if responsible_id == member["user_id"]:
                member["responsible_mission_count"] = max(0, member["responsible_mission_count"] - 1)

    trend = conn.execute(trend_sql, trend_params).fetchone()
    metrics.update(trend)

    return {
        "source": "base de données opérationnelle de l'organisation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metrics": metrics,
        "recent_missions": [
            {
                "title": row["title"],
                "status": row["status"],
                "task_count": row["task_count"],
                "completed_task_count": row["completed_task_count"],
            }
            for row in recent_missions[:8]
        ],
        "attention_missions": [
            {
                "title": row["title"],
                "status": row["status"],
                "pending_approval_count": row["pending_approval_count"],
            }
            for row in attention_missions[:8]
        ],
        "upcoming_and_overdue_tasks": [
            {
                "title": row["title"],
                "mission_title": row["mission_title"],
                "status": row["status"],
                "priority": row["priority"],
                "due_at": row["due_at"],
            }
            for row in upcoming_tasks[:10]
        ],
        "team_workload": [
            {
                "display_name": _safe_member_label(row["display_name"], index),
                "role": row["role"],
                "assigned_task_count": row["assigned_task_count"],
                "overdue_task_count": row["overdue_task_count"],
                "blocked_task_count": row["blocked_task_count"],
                "responsible_mission_count": row["responsible_mission_count"],
            }
            for index, row in enumerate(team[:20])
        ],
        "active_tasks": [
            {
                "title": row["title"],
                "mission_title": row["mission_title"],
                "status": row["status"],
                "priority": row["priority"],
                "due_at": row["due_at"],
                "assigned_name": _safe_member_label(row["assigned_name"], index) if row["assigned_name"] else None,
                "blocked_reason": row["blocked_reason"],
            }
            for index, row in enumerate(active_tasks[:12])
        ],
        "recent_activity": [
            {
                "type": row.get("event_type") or row.get("title") or "activité de tâche",
                "created_at": row["created_at"],
                "mission": row.get("mission_title"),
            }
            for row in recent_activity[:8]
        ],
    }
