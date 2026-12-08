"""Persistance privée des opportunités professionnelles vérifiées."""

from urllib.parse import urlparse
from uuid import UUID

from fastapi import HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb

from app.auth import AuthUser

_ALLOWED_STATUSES = {"saved", "shortlisted", "applied", "rejected", "archived"}


def _clean_text(value, limit: int = 2000) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned[:limit] if cleaned else None


def _valid_url(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value[:2000]


def save_research_results(
    conn: Connection, *, user_id: UUID, mission_id: UUID | None, opportunities: list[dict]
) -> int:
    """Enregistre seulement les offres dotées d'un intitulé et d'une URL directe HTTP(S)."""
    saved = 0
    for item in opportunities[:20]:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("title"), 300)
        url = _valid_url(item.get("url"))
        if not title or not url:
            continue
        requirements = item.get("requirements")
        if not isinstance(requirements, list):
            requirements = []
        requirements = [text[:500] for text in requirements if isinstance(text, str) and text.strip()][:30]
        score = item.get("fit_score")
        if not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 100:
            score = None
        row = conn.execute(
            """
            insert into public.job_opportunities (
                user_id, mission_id, title, company, location, contract_type, salary,
                published_at, deadline, description, requirements, source_url,
                source_name, fit_score, fit_summary
            )
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (user_id, source_url) do update set
                mission_id = excluded.mission_id,
                title = excluded.title,
                company = coalesce(excluded.company, job_opportunities.company),
                location = coalesce(excluded.location, job_opportunities.location),
                contract_type = coalesce(excluded.contract_type, job_opportunities.contract_type),
                salary = coalesce(excluded.salary, job_opportunities.salary),
                published_at = coalesce(excluded.published_at, job_opportunities.published_at),
                deadline = coalesce(excluded.deadline, job_opportunities.deadline),
                description = coalesce(excluded.description, job_opportunities.description),
                requirements = case when excluded.requirements = '[]'::jsonb
                                    then job_opportunities.requirements else excluded.requirements end,
                source_name = coalesce(excluded.source_name, job_opportunities.source_name),
                fit_score = coalesce(excluded.fit_score, job_opportunities.fit_score),
                fit_summary = coalesce(excluded.fit_summary, job_opportunities.fit_summary),
                updated_at = clock_timestamp()
            returning id
            """,
            (
                user_id, mission_id, title, _clean_text(item.get("company"), 240),
                _clean_text(item.get("location"), 240), _clean_text(item.get("contract_type"), 120),
                _clean_text(item.get("salary"), 160), _clean_text(item.get("published_at"), 120),
                _clean_text(item.get("deadline"), 120), _clean_text(item.get("description"), 4000),
                Jsonb(requirements), url, _clean_text(item.get("source"), 200), score,
                _clean_text(item.get("fit_summary"), 2000),
            ),
        ).fetchone()
        if row:
            saved += 1
    conn.commit()
    return saved


def list_opportunities(
    conn: Connection, actor: AuthUser, *, status: str | None = None, limit: int = 50
) -> list[dict]:
    if status is not None and status not in _ALLOWED_STATUSES:
        raise HTTPException(status_code=422, detail="Statut d'opportunité invalide")
    return conn.execute(
        """
        select id, mission_id, title, company, location, contract_type, salary,
               published_at, deadline, description, requirements, source_url,
               source_name, fit_score, fit_summary, status, created_at, updated_at
        from public.job_opportunities
        where user_id = %s and (%s::text is null or status = %s::text)
        order by fit_score desc nulls last, created_at desc
        limit %s
        """,
        (actor.id, status, status, limit),
    ).fetchall()


def update_status(conn: Connection, actor: AuthUser, opportunity_id: UUID, status: str) -> dict:
    if status not in _ALLOWED_STATUSES:
        raise HTTPException(status_code=422, detail="Statut d'opportunité invalide")
    row = conn.execute(
        """
        update public.job_opportunities
        set status = %s, updated_at = clock_timestamp()
        where id = %s and user_id = %s
        returning id, mission_id, title, company, location, contract_type, salary,
                  published_at, deadline, description, requirements, source_url,
                  source_name, fit_score, fit_summary, status, created_at, updated_at
        """,
        (status, opportunity_id, actor.id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Opportunité introuvable")
    return row
