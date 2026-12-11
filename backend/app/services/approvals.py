"""Validation humaine des actions sensibles.

Règles appliquées côté serveur :
- seul un utilisateur avec la permission approval:decide peut décider ;
- le demandeur ne peut pas valider sa propre demande (séparation des tâches) ;
- une demande ne peut être décidée qu'une fois (verrou FOR UPDATE et statut pending).
"""

from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection

from app.access import require_capability
from app.agents.base import LLMClient
from app.audit import record_event
from app.auth import AuthUser
from app.orchestrator.graph import resume_mission
from app.permissions import Capability
from app.services import connectors as connector_service
from app.services import missions as mission_db


def list_approvals(conn: Connection, actor: AuthUser, organization_id: UUID, status: str) -> list[dict]:
    require_capability(conn, actor, organization_id, Capability.MISSION_READ)
    return conn.execute(
        """
        select a.id, a.task_id, t.mission_id, t.agent_key, t.title as task_title,
               a.status, a.action_summary, a.requested_by, a.decided_by,
               a.decision_note, a.created_at, a.decided_at,
               coalesce(t.output->'draft'->'actions', '[]'::jsonb) as action_payload
        from public.approvals a
        join public.tasks t on t.id = a.task_id
        where a.organization_id = %s and a.status = %s
        order by a.created_at
        """,
        (organization_id, status),
    ).fetchall()


def decide_approval(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    approval_id: UUID,
    decision: str,
    note: str | None,
    llm: LLMClient | None,
) -> dict:
    membership = require_capability(conn, actor, organization_id, Capability.APPROVAL_DECIDE)
    row = conn.execute(
        """
        select a.id, a.status, a.requested_by, a.task_id, t.mission_id, t.agent_key, t.output
        from public.approvals a
        join public.tasks t on t.id = a.task_id
        where a.id = %s and a.organization_id = %s
        for update of a
        """,
        (approval_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Demande d'approbation introuvable")
    if row["status"] != "pending":
        raise HTTPException(status_code=409, detail="Cette demande a déjà été traitée")
    if row["requested_by"] == actor.id:
        raise HTTPException(status_code=403, detail="Le demandeur ne peut pas valider sa propre demande")

    new_status = "approved" if decision == "approve" else "rejected"
    conn.execute(
        """
        update public.approvals
        set status = %s, decided_by = %s, decided_at = clock_timestamp(), decision_note = %s
        where id = %s
        """,
        (new_status, actor.id, note, approval_id),
    )
    record_event(
        conn,
        organization_id,
        actor.id,
        "approval.decided",
        {"approval_id": str(approval_id), "task_id": str(row["task_id"]), "decision": new_status},
    )
    # La décision est validée ICI, ce qui libère le verrou FOR UPDATE pris plus haut avant
    # même d'entrer dans resume_mission (qui peut déclencher plusieurs appels IA). Deux
    # effets : (1) une seconde tentative de décision concurrente, qui bloquait jusqu'ici en
    # attendant la fin de toute la reprise, est désormais débloquée dès que la décision est
    # enregistrée, et voit immédiatement le nouveau statut (409) ; (2) si la reprise échoue
    # ensuite de façon inattendue, la décision humaine reste acquise plutôt que perdue.
    conn.commit()
    # L'approbation est consommée avant l'appel fournisseur : un double clic ne peut
    # pas déclencher deux envois. Aucun retry automatique après un résultat incertain.
    task_output = row.get("output") or {}
    draft = task_output.get("draft") or {}
    proposals = draft.get("actions") or []
    if decision == "approve" and proposals:
        try:
            execution = connector_service.execute_agent_action(
                conn, actor, organization_id, row["agent_key"], proposals[0], row["requested_by"]
            )
        except HTTPException as exc:
            execution = {"executed": False, "error": exc.detail}
        mission_db.merge_task_output(conn, task_id=row["task_id"], output={"execution": execution})
        conn.commit()
    result = resume_mission(
        conn,
        organization_id=organization_id,
        actor=actor,
        actor_role=membership.role,
        mission_id=row["mission_id"],
        llm=llm,
    )
    # La reprise produit toujours un message côté ATLAS (synthèse, échec, ou nouvelle
    # pause) : on l'enregistre dans l'historique de la conversation, exactement comme
    # post_message le fait après une mission démarrée directement depuis le chat.
    # Une mission n'est pas toujours liée à une conversation (conversation_id nullable,
    # "on delete set null") : dans ce cas il n'y a nulle part où écrire le message.
    conversation_id = result["mission"]["conversation_id"]
    if conversation_id is not None:
        conn.execute(
            """
            insert into public.messages (organization_id, conversation_id, role, agent_key, content)
            values (%s, %s, 'assistant', 'atlas', %s)
            """,
            (organization_id, conversation_id, result["message"]),
        )
        conn.commit()
    return result
