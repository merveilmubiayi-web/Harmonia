"""Lecture et mise à jour du profil personnel et professionnel d'un utilisateur."""

from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.auth import AuthUser


PERSONAL_FIELDS = {"display_name", "phone", "location", "timezone", "preferred_language"}
PROFESSIONAL_FIELDS = {
    "headline", "summary", "current_role", "company_name", "industry",
    "skills", "experience", "education", "job_preferences", "availability",
}
JSON_FIELDS = {"experience", "education", "job_preferences", "availability"}


def _ident(name: str) -> str:
    """Quote an SQL identifier after it has been checked against a fixed allowlist."""
    return '"' + name.replace('"', '""') + '"'


def read_profile(conn: Connection, actor: AuthUser) -> dict:
    conn.execute(
        """
        insert into public.profiles (id, display_name)
        values (%s, %s)
        on conflict (id) do nothing
        """,
        (actor.id, actor.email.split("@")[0] if actor.email else None),
    )
    personal = conn.execute(
        """
        select id, display_name, phone, location, timezone, preferred_language,
               created_at, updated_at
        from public.profiles where id = %s
        """,
        (actor.id,),
    ).fetchone()
    professional = conn.execute(
        """
        select headline, summary, "current_role", company_name, industry, skills,
               experience, education, job_preferences, availability, created_at, updated_at
        from public.professional_profiles where user_id = %s
        """,
        (actor.id,),
    ).fetchone()
    return {"personal": personal, "professional": professional}


def update_profile(conn: Connection, actor: AuthUser, personal: dict | None, professional: dict | None) -> dict:
    if personal:
        fields = {key: value for key, value in personal.items() if key in PERSONAL_FIELDS}
        conn.execute(
            "insert into public.profiles (id) values (%s) on conflict (id) do nothing",
            (actor.id,),
        )
        if fields:
            assignments = ", ".join(f"{_ident(key)} = %s" for key in fields)
            conn.execute(
                f"update public.profiles set {assignments}, updated_at = clock_timestamp() where id = %s",
                (*fields.values(), actor.id),
            )

    if professional:
        fields = {key: value for key, value in professional.items() if key in PROFESSIONAL_FIELDS}
        if fields:
            columns = ["user_id", *(_ident(key) for key in fields)]
            values = [actor.id, *(Jsonb(value) if key in JSON_FIELDS else value for key, value in fields.items())]
            placeholders = ", ".join(["%s"] * len(columns))
            updates = ", ".join(
                f"{_ident(key)} = EXCLUDED.{_ident(key)}" for key in fields
            )
            conn.execute(
                f"""
                insert into public.professional_profiles ({", ".join(columns)})
                values ({placeholders})
                on conflict (user_id) do update
                set {updates}, updated_at = clock_timestamp()
                """,
                values,
            )

    return read_profile(conn, actor)


def load_agent_context(conn: Connection, actor: AuthUser) -> dict:
    """Charge uniquement le contexte professionnel du propriétaire, sans données de contact."""
    row = conn.execute(
        """
        select
            p.display_name,
            p.location,
            p.preferred_language,
            pp.headline,
            pp.summary,
            pp."current_role",
            pp.company_name,
            pp.industry,
            pp.skills,
            pp.experience,
            pp.education,
            pp.job_preferences,
            pp.availability
        from public.profiles p
        left join public.professional_profiles pp on pp.user_id = p.id
        where p.id = %s
        """,
        (actor.id,),
    ).fetchone()
    if row is None:
        return {}
    return {key: value for key, value in row.items() if value not in (None, "", [], {})}
