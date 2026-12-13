"""Persistance des missions, tâches et demandes d'approbation.

Ce module ne contient aucune règle de décision : il lit et écrit, les règles sont dans
l'orchestrateur et dans les services d'approbation.
"""

from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb


def _json(value: dict | None):
    return Jsonb(value) if value is not None else None


def insert_mission(
    conn: Connection,
    *,
    organization_id: UUID,
    conversation_id: UUID | None,
    created_by: UUID,
    title: str,
    objective: str,
    model_id: str | None = None,
    reasoning_effort: str | None = None,
) -> dict:
    return conn.execute(
        """
        insert into public.missions (organization_id, conversation_id, created_by, responsible_user_id, title, objective, status, model_id, reasoning_effort)
        values (%s, %s, %s, %s, %s, %s, 'running', %s, %s)
        returning id, organization_id, conversation_id, title, objective, status, model_id, reasoning_effort, created_at
        """,
        (organization_id, conversation_id, created_by, created_by, title, objective, model_id, reasoning_effort),
    ).fetchone()


def lock_mission(conn: Connection, *, organization_id: UUID, mission_id: UUID) -> dict:
    row = conn.execute(
        """
        select id, objective, status
        from public.missions
        where id = %s and organization_id = %s
        for update
        """,
        (mission_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    return row


def set_mission_status(conn: Connection, *, mission_id: UUID, status: str) -> None:
    conn.execute("update public.missions set status = %s where id = %s", (status, mission_id))


def fail_active_execution(
    conn: Connection, *, mission_id: UUID, category: str, message: str
) -> None:
    """Clôture une exécution en échec, mais conserve la reprise si le plan n'a pas encore créé de tâches."""
    has_tasks = conn.execute(
        "select exists(select 1 from public.tasks where mission_id = %s) as value",
        (mission_id,),
    ).fetchone()["value"]
    if not has_tasks:
        # Une panne pendant la planification est récupérable : « continuer » doit
        # pouvoir relancer le plan au lieu de rendre la mission définitivement échouée.
        conn.execute(
            "update public.missions set status = 'paused' where id = %s and status = 'running'",
            (mission_id,),
        )
        return

    failure = Jsonb({
        "error": "mission_execution_failed",
        "category": category,
        "retryable": False,
        "message": message,
    })
    conn.execute(
        """
        update public.tasks
        set status = 'failed',
            output = coalesce(output, '{}'::jsonb) || %s
        where mission_id = %s and status in ('queued', 'running')
          and exists (
              select 1 from public.missions
              where id = %s and status = 'running'
          )
        """,
        (failure, mission_id, mission_id),
    )
    conn.execute(
        "update public.missions set status = 'failed' where id = %s and status = 'running'",
        (mission_id,),
    )


def finalize_mission_status(conn: Connection, *, mission_id: UUID, status: str) -> str:
    """Finalise atomiquement sans écraser une interruption arrivée pendant la synthèse."""
    row = conn.execute(
        """
        update public.missions
        set status = %s
        where id = %s and status <> 'paused'
        returning status
        """,
        (status, mission_id),
    ).fetchone()
    if row is not None:
        return row["status"]
    current = conn.execute(
        "select status from public.missions where id = %s",
        (mission_id,),
    ).fetchone()
    if current is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    return current["status"]


def get_mission_status(conn: Connection, *, organization_id: UUID, mission_id: UUID) -> str:
    row = conn.execute(
        "select status from public.missions where id = %s and organization_id = %s",
        (mission_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    return row["status"]


def cancel_mission(conn: Connection, *, organization_id: UUID, mission_id: UUID) -> dict:
    """Met une mission en pause sans perdre les tâches, résultats ni validations."""
    mission = conn.execute(
        "select id, status from public.missions where id = %s and organization_id = %s for update",
        (mission_id, organization_id),
    ).fetchone()
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    if mission["status"] in {"completed", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="Cette mission est déjà terminée.")
    if mission["status"] == "paused":
        raise HTTPException(status_code=409, detail="Cette mission est déjà interrompue.")
    conn.execute(
        "update public.missions set status = 'paused' where id = %s",
        (mission_id,),
    )
    conn.commit()
    return {"mission_id": mission_id, "status": "paused"}


def insert_task(
    conn: Connection,
    *,
    organization_id: UUID,
    mission_id: UUID,
    position: int,
    agent_key: str,
    title: str,
    instruction: str,
    action: str,
    status: str,
    output: dict | None = None,
) -> dict:
    return conn.execute(
        """
        insert into public.tasks (organization_id, mission_id, position, agent_key, title, input, output, status)
        values (%s, %s, %s, %s, %s, %s, %s, %s)
        returning id, agent_key, title, status
        """,
        (
            organization_id,
            mission_id,
            position,
            agent_key,
            title,
            Jsonb({"instruction": instruction, "action": action}),
            _json(output),
            status,
        ),
    ).fetchone()


def set_task_state(conn: Connection, *, task_id: UUID, status: str, output: dict | None) -> None:
    conn.execute(
        "update public.tasks set status = %s, output = %s where id = %s",
        (status, _json(output), task_id),
    )


def append_task_activity(conn: Connection, *, task_id: UUID, event: dict) -> None:
    """Ajoute un événement opérationnel à la sortie de la tâche sans écraser son résultat."""
    conn.execute(
        """
        update public.tasks
        set output = jsonb_set(
            coalesce(output, '{}'::jsonb),
            '{activity}',
            coalesce(output->'activity', '[]'::jsonb) || %s,
            true
        )
        where id = %s
        """,
        (Jsonb([event]), task_id),
    )


def requeue_running_tasks(conn: Connection, *, mission_id: UUID) -> None:
    """Réarme les tâches laissées 'running' par un processus qui a disparu.

    L'appelant doit détenir le verrou d'exécution exclusif de la mission : cela garantit
    qu'aucun agent vivant n'est encore en train de produire le résultat.
    """
    conn.execute(
        """
        update public.tasks
        set status = 'queued',
            output = coalesce(output, '{}'::jsonb) || %s
        where mission_id = %s and status = 'running'
        """,
        (Jsonb({"message": "Étape interrompue avant sa validation ; elle sera reprise."}), mission_id),
    )


def cancel_queued_tasks(conn: Connection, *, mission_id: UUID) -> None:
    conn.execute(
        """
        update public.tasks
        set status = 'cancelled',
            output = coalesce(output, '{}'::jsonb) || %s
        where mission_id = %s and status = 'queued'
        """,
        (Jsonb({"message": "Tâche annulée à la demande de l'utilisateur."}), mission_id),
    )


def merge_task_output(conn: Connection, *, task_id: UUID, output: dict) -> None:
    """Fusionne le résultat final avec les événements déjà publiés pendant l'exécution."""
    conn.execute(
        "update public.tasks set output = coalesce(output, '{}'::jsonb) || %s where id = %s",
        (Jsonb(output), task_id),
    )


def list_tasks(conn: Connection, mission_id: UUID) -> list[dict]:
    return conn.execute(
        """
        select id, agent_key, title, status, input, output, position, created_at, blocked_at
        from public.tasks
        where mission_id = %s
        order by position, created_at
        """,
        (mission_id,),
    ).fetchall()


def insert_approval(
    conn: Connection,
    *,
    organization_id: UUID,
    task_id: UUID,
    requested_by: UUID,
    action_summary: str,
) -> UUID:
    row = conn.execute(
        """
        insert into public.approvals (organization_id, task_id, requested_by, action_summary)
        values (%s, %s, %s, %s)
        returning id
        """,
        (organization_id, task_id, requested_by, action_summary),
    ).fetchone()
    return row["id"]


def latest_approval(conn: Connection, task_id: UUID) -> dict | None:
    return conn.execute(
        """
        select id, status, decision_note
        from public.approvals
        where task_id = %s
        order by created_at desc
        limit 1
        """,
        (task_id,),
    ).fetchone()


def get_mission_detail(conn: Connection, *, organization_id: UUID, mission_id: UUID) -> dict:
    mission = conn.execute(
        """
        select id, conversation_id, title, objective, status, created_by, created_at, updated_at
        from public.missions
        where id = %s and organization_id = %s
        """,
        (mission_id, organization_id),
    ).fetchone()
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    pending = conn.execute(
        """
        select a.id, a.task_id, a.action_summary, a.status, a.created_at
        from public.approvals a
        join public.tasks t on t.id = a.task_id
        where t.mission_id = %s and a.status = 'pending'
        order by a.created_at
        """,
        (mission_id,),
    ).fetchall()
    return {"mission": mission, "tasks": list_tasks(conn, mission_id), "pending_approvals": pending}


def list_missions(conn: Connection, organization_id: UUID, limit: int = 50) -> list[dict]:
    return conn.execute(
        """
        select id, conversation_id, title, status, created_by, created_at, updated_at
        from public.missions
        where organization_id = %s and archived_at is null
        order by created_at desc
        limit %s
        """,
        (organization_id, limit),
    ).fetchall()


def archive_mission(conn: Connection, *, organization_id: UUID, mission_id: UUID) -> dict:
    """Masque une mission terminée sans supprimer ses conversations, tâches ni résultats."""
    row = conn.execute(
        "select id, status from public.missions where id = %s and organization_id = %s for update",
        (mission_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mission introuvable")
    if row["status"] not in {"completed", "failed", "cancelled", "paused"}:
        raise HTTPException(status_code=409, detail="Une mission active doit être arrêtée avant archivage.")
    conn.execute(
        "update public.missions set archived_at = now() where id = %s and organization_id = %s",
        (mission_id, organization_id),
    )
    conn.commit()
    return {"mission_id": mission_id, "archived": True}
