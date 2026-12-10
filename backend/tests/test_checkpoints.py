"""Tests PostgreSQL du checkpointing et de la reprise après interruption."""

from typing import TypedDict
from uuid import uuid4

import psycopg
import pytest
from langgraph.graph import END, START, StateGraph

from app.orchestrator.checkpoints import CHECKPOINT_SCHEMA, mission_checkpointer


class CounterState(TypedDict):
    value: int


def test_checkpoint_tables_are_isolated_and_setup_is_repeatable(migrated_db_url):
    with mission_checkpointer(migrated_db_url) as saver:
        saver.setup()
        assert saver.get_tuple({"configurable": {"thread_id": str(uuid4())}}) is None

    # Un second worker peut initialiser le saver sans recréer ni perdre les migrations.
    with mission_checkpointer(migrated_db_url) as saver:
        saver.setup()

    with psycopg.connect(migrated_db_url) as conn:
        isolated = conn.execute(
            "select to_regclass(%s)",
            (f"{CHECKPOINT_SCHEMA}.checkpoint_migrations",),
        ).fetchone()[0]
        public_table = conn.execute(
            "select to_regclass('public.checkpoint_migrations')"
        ).fetchone()[0]

    assert isolated is not None
    assert public_table is None


def test_checkpoint_survives_new_connection_and_resumes_failed_superstep(migrated_db_url):
    thread_id = str(uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    attempts = {"count": 0}

    def flaky_step(state: CounterState) -> dict:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("simulated worker interruption")
        return {"value": state["value"] + 1}

    builder = StateGraph(CounterState)
    builder.add_node("work", flaky_step)
    builder.add_edge(START, "work")
    builder.add_edge("work", END)

    with mission_checkpointer(migrated_db_url) as saver:
        graph = builder.compile(checkpointer=saver)
        with pytest.raises(RuntimeError, match="simulated worker interruption"):
            graph.invoke({"value": 41}, config=config, durability="sync")

    # Nouvelle connexion, nouveau saver et nouveau graphe : le thread_id retrouve
    # le checkpoint de la super-étape interrompue au lieu de repartir d'un état vierge.
    with mission_checkpointer(migrated_db_url) as saver:
        graph = builder.compile(checkpointer=saver)
        result = graph.invoke(None, config=config, durability="sync")

    assert result["value"] == 42
    assert attempts["count"] == 2
