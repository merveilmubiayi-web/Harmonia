"""Gestion isolée des checkpoints LangGraph des missions ATLAS."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

CHECKPOINT_SCHEMA = "harmonia_checkpoints"
_SETUP_LOCK_KEY = "harmonia:mission-checkpoints:schema-setup"


@contextmanager
def mission_checkpointer(database_url: str | None) -> Iterator[PostgresSaver]:
    """Ouvre un saver par exécution, dans un schéma séparé du modèle métier.

    La connexion est dédiée au saver : elle ne partage jamais la transaction ni les
    verrous métier de la requête FastAPI. Le schéma et les migrations sont initialisés
    sous verrou consultatif PostgreSQL afin d'éviter les courses entre workers Render.
    """
    if not database_url:
        raise RuntimeError("DATABASE_URL est obligatoire pour persister les checkpoints des missions.")

    conn = psycopg.connect(
        database_url,
        autocommit=True,
        row_factory=dict_row,
        prepare_threshold=0,
    )
    try:
        # Nom de schéma constant, non dérivé d'une entrée utilisateur.
        conn.execute(f"CREATE SCHEMA IF NOT EXISTS {CHECKPOINT_SCHEMA}")
        conn.execute(f"SET search_path TO {CHECKPOINT_SCHEMA}")

        conn.execute(
            "SELECT pg_advisory_lock(hashtextextended(%s, 0))",
            (_SETUP_LOCK_KEY,),
        )
        try:
            saver = PostgresSaver(
                conn,
                serde=JsonPlusSerializer(allowed_msgpack_modules=None),
            )
            saver.setup()
        finally:
            conn.execute(
                "SELECT pg_advisory_unlock(hashtextextended(%s, 0))",
                (_SETUP_LOCK_KEY,),
            )

        yield saver
    finally:
        conn.close()
