"""Connexion PostgreSQL (Supabase) côté serveur.

Une connexion par requête, dans une seule transaction : validée si la requête
réussit, annulée sinon. Aucune écriture partielle ne reste en base.
"""

import logging
from collections.abc import Iterator

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row

from app.config import get_settings

logger = logging.getLogger(__name__)


def get_conn() -> Iterator[psycopg.Connection]:
    settings = get_settings()
    if not settings.database_url:
        logger.error(
            "Configuration PostgreSQL absente: DATABASE_URL détectée=%s",
            bool(__import__("os").environ.get("DATABASE_URL")),
        )
        raise HTTPException(status_code=503, detail="Base de données non configurée")
    try:
        conn = psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=10)
    except psycopg.Error as exc:
        # Ne jamais journaliser l'URI : elle contient les identifiants PostgreSQL.
        logger.exception("Connexion PostgreSQL impossible (type=%s)", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Connexion à la base de données indisponible") from exc
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
