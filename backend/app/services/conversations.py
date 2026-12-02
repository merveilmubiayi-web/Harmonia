"""Conversations et messages. Un message utilisateur déclenche toujours ATLAS côté serveur."""

from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection

from app.access import require_capability
from app.agents.base import LLMClient
from app.audit import record_event
from app.auth import AuthUser
from app.orchestrator.graph import start_mission
from app.permissions import Capability


def _get_conversation(conn: Connection, organization_id: UUID, conversation_id: UUID) -> dict:
    row = conn.execute(
        """
        select id, organization_id, title, created_by, created_at, updated_at
        from public.conversations
        where id = %s and organization_id = %s
        """,
        (conversation_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation introuvable")
    return row


def list_conversations(conn: Connection, actor: AuthUser, organization_id: UUID) -> list[dict]:
    require_capability(conn, actor, organization_id, Capability.MISSION_READ)
    return conn.execute(
        """
        select id, title, created_by, created_at, updated_at
        from public.conversations
        where organization_id = %s
        order by updated_at desc
        """,
        (organization_id,),
    ).fetchall()


def create_conversation(conn: Connection, actor: AuthUser, organization_id: UUID, title: str) -> dict:
    require_capability(conn, actor, organization_id, Capability.MISSION_CREATE)
    row = conn.execute(
        """
        insert into public.conversations (organization_id, created_by, title)
        values (%s, %s, %s)
        returning id, title, created_by, created_at, updated_at
        """,
        (organization_id, actor.id, title.strip()),
    ).fetchone()
    record_event(conn, organization_id, actor.id, "conversation.created", {"conversation_id": str(row["id"])})
    return row


def list_messages(conn: Connection, actor: AuthUser, organization_id: UUID, conversation_id: UUID) -> list[dict]:
    require_capability(conn, actor, organization_id, Capability.MISSION_READ)
    _get_conversation(conn, organization_id, conversation_id)
    return conn.execute(
        """
        select id, role, agent_key, content, created_at
        from public.messages
        where conversation_id = %s
        order by created_at, id
        """,
        (conversation_id,),
    ).fetchall()


def post_message(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    conversation_id: UUID,
    content: str,
    llm: LLMClient | None,
) -> dict:
    membership = require_capability(conn, actor, organization_id, Capability.MISSION_CREATE)
    _get_conversation(conn, organization_id, conversation_id)

    user_message = conn.execute(
        """
        insert into public.messages (organization_id, conversation_id, role, content)
        values (%s, %s, 'user', %s)
        returning id
        """,
        (organization_id, conversation_id, content),
    ).fetchone()
    record_event(
        conn,
        organization_id,
        actor.id,
        "message.received",
        {"conversation_id": str(conversation_id), "message_id": str(user_message["id"])},
    )
    # Le message de l'utilisateur est acquis avant de lancer ATLAS, qui peut enchaîner
    # plusieurs appels IA : une panne pendant la mission ne fait jamais perdre le message.
    conn.commit()

    result = start_mission(
        conn,
        organization_id=organization_id,
        actor=actor,
        actor_role=membership.role,
        conversation_id=conversation_id,
        objective=content,
        llm=llm,
    )
    conn.execute(
        """
        insert into public.messages (organization_id, conversation_id, role, agent_key, content)
        values (%s, %s, 'assistant', 'atlas', %s)
        """,
        (organization_id, conversation_id, result["message"]),
    )
    conn.commit()
    return result
