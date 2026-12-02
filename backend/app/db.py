"""Connexion PostgreSQL (Supabase) côté serveur.

Une connexion par requête, dans une seule transaction : validée si la requête
réussit, annulée sinon. Aucune écriture partielle ne reste en base.
"""

from collections.abc import Iterator

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row

from app.config import get_settings


def get_conn() -> Iterator[psycopg.Connection]:
    settings = get_settings()
    if not settings.database_url:
        raise HTTPException(status_code=503, detail="Base de données non configurée")
    conn = psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=10)
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
