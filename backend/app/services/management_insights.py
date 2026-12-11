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
    "en retard", "retard",
    "echeance", "echeances", "activite de l entreprise", "activite de l equipe",
    "activites recentes", "performance", "kpi", "indicateur", "indicateurs",
    "chiffre d affaires", "rentabilite", "budget", "depenses", "couts", "marge", "revenus",
    "charge de travail", "charge de l equipe", "equipe", "blocage", "bloque",
    "validation", "validations", "validation en attente", "validations en attente", "avancement",
    "rapport d activite", "synthese de l entreprise", "synthese de l activite", "progression",
    "pilotage", "tableau de bord", "comment se porte",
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


def get_management_context(conn: Connection, actor: AuthUser, organization_id: UUID) -> dict:
    """Construit un instantané compact et tenant-scoped, sans données de conversation."""
    dashboard = get_dashboard(conn, actor, organization_id)
    operations = get_operations(conn, actor, organization_id)
    trend = conn.execute(
        """
        select
          count(*) filter (where created_at >= now() - interval '30 days')::integer as tasks_created_30d,
          count(*) filter (where status='completed'
            and updated_at >= now() - interval '30 days')::integer as completed_tasks_30d,
          count(*) filter (where status='failed'
            and updated_at >= now() - interval '30 days')::integer as failed_tasks_30d
        from public.tasks
        where organization_id=%s
        """,
        (organization_id,),
    ).fetchone()

    return {
        "source": "base de données opérationnelle de l'organisation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metrics": {**dashboard["metrics"], **trend},
        "recent_missions": [
            {
                "title": row["title"],
                "status": row["status"],
                "task_count": row["task_count"],
                "completed_task_count": row["completed_task_count"],
            }
            for row in dashboard["recent_missions"][:8]
        ],
        "attention_missions": [
            {
                "title": row["title"],
                "status": row["status"],
                "pending_approval_count": row["pending_approval_count"],
            }
            for row in dashboard["attention_missions"][:8]
        ],
        "upcoming_and_overdue_tasks": [
            {
                "title": row["title"],
                "mission_title": row["mission_title"],
                "status": row["status"],
                "priority": row["priority"],
                "due_at": row["due_at"],
            }
            for row in dashboard["upcoming_tasks"][:10]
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
            for index, row in enumerate(operations["team"][:20])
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
            for index, row in enumerate(operations["tasks"][:12])
        ],
        "recent_activity": [
            {
                "type": row.get("event_type") or row.get("title") or "activité de tâche",
                "created_at": row["created_at"],
                "mission": row.get("mission_title"),
            }
            for row in dashboard["recent_activity"][:8]
        ],
    }
