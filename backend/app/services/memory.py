"""Durable, tenant-aware memory shared with Atlas and its specialists."""

import re
from uuid import UUID

from psycopg import Connection

ALLOWED_CATEGORIES = {
    "preference", "professional", "project", "decision", "goal", "workflow", "identity"
}
SENSITIVE_MARKERS = re.compile(
    r"\b(?:password|mot de passe|secret|api[_ -]?key|token|clé privée|"
    r"diagnostic médical|maladie|religion|orientation sexuelle|"
    r"opinions politiques|numéro de carte bancaire)\b|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
    re.IGNORECASE,
)


def load_memory_context(
    conn: Connection,
    user_id: UUID,
    organization_id: UUID | None = None,
    limit: int = 30,
) -> list[dict]:
    """Load only the current user's memories and, when scoped, their org's shared memories."""
    rows = conn.execute(
        """
        select scope, category, content, confidence, updated_at
        from public.agent_memories
        where status='active'
          and (
            (scope='user' and user_id=%s)
            or (scope='organization' and organization_id=%s)
          )
        order by
          case category
            when 'professional' then 0
            when 'project' then 1
            when 'decision' then 2
            when 'preference' then 3
            else 4
          end,
          updated_at desc
        limit %s
        """,
        (user_id, organization_id, max(1, min(limit, 50))),
    ).fetchall()
    return [
        {
            "scope": row["scope"],
            "category": row["category"],
            "content": row["content"],
            "confidence": float(row["confidence"]),
        }
        for row in rows
    ]


def save_memory_candidates(
    conn: Connection,
    *,
    user_id: UUID,
    organization_id: UUID,
    candidates: list[dict],
    conversation_id: UUID | None = None,
    mission_id: UUID | None = None,
    limit: int = 4,
) -> int:
    """Persist a few durable, non-sensitive facts extracted from a conversation."""
    saved = 0
    for candidate in candidates[: max(0, min(limit, 6))]:
        if not isinstance(candidate, dict):
            continue
        scope = candidate.get("scope", "user")
        category = candidate.get("category")
        content = candidate.get("content")
        confidence = candidate.get("confidence", 0.8)
        if scope not in {"user", "organization"} or category not in ALLOWED_CATEGORIES:
            continue
        if not isinstance(content, str):
            continue
        content = " ".join(content.split()).strip()
        if len(content) < 8 or len(content) > 1200 or SENSITIVE_MARKERS.search(content):
            continue
        try:
            confidence = float(confidence)
        except (TypeError, ValueError):
            continue
        if not 0.75 <= confidence <= 1:
            continue

        owner_id = user_id if scope == "user" else None
        org_id = None if scope == "user" else organization_id
        duplicate = conn.execute(
            """
            select id from public.agent_memories
            where scope=%s and category=%s and status='active'
              and lower(content)=lower(%s)
              and ((scope='user' and user_id=%s) or (scope='organization' and organization_id=%s))
            limit 1
            """,
            (scope, category, content, owner_id, org_id),
        ).fetchone()
        if duplicate:
            conn.execute(
                "update public.agent_memories set confidence=%s, updated_at=clock_timestamp() where id=%s",
                (confidence, duplicate["id"]),
            )
            saved += 1
            continue
        conn.execute(
            """
            insert into public.agent_memories
              (scope, user_id, organization_id, created_by, category, content,
               confidence, source_conversation_id, source_mission_id)
            values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (scope, owner_id, org_id, user_id, category, content, confidence, conversation_id, mission_id),
        )
        saved += 1
    if saved:
        conn.commit()
    return saved
