"""Worker durable ATLAS : python -m app.mission_worker (depuis backend/)."""
import logging
import os
import signal
import threading
import time
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from app.agents.llm import OpenAIJSONClient, get_selected_llm
from app.auth import AuthUser
from app.config import get_settings
from app.orchestrator.graph import resume_mission
from app.orchestrator.checkpoints import mission_checkpointer
from app.permissions import Role
from app.services import mission_queue

logger = logging.getLogger("harmonia.mission_worker")
LEASE_SECONDS = 300
POLL_SECONDS = 2


def _connect():
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL est obligatoire pour le worker de missions.")
    return psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=10)


def _llm(job: dict | None = None):
    settings = get_settings()
    if job and job.get("model_id"):
        return get_selected_llm(job["model_id"], job.get("reasoning_effort"), settings)
    provider = settings.llm_provider.strip().lower()
    if provider == "openrouter":
        if not settings.openrouter_api_key:
            return None
        return OpenAIJSONClient(
            settings.openrouter_api_key, settings.openrouter_model,
            base_url=settings.openrouter_base_url,
        )
    if provider == "openai":
        if not settings.openai_api_key:
            return None
        return OpenAIJSONClient(settings.openai_api_key, settings.openai_model)
    raise RuntimeError("LLM_PROVIDER doit être 'openai' ou 'openrouter'.")


def _heartbeat_loop(job: dict, worker_id: str, stop: threading.Event) -> None:
    while not stop.wait(LEASE_SECONDS // 3):
        try:
            with _connect() as conn:
                alive = mission_queue.heartbeat(
                    conn, job["id"], worker_id, job["lease_generation"], LEASE_SECONDS
                )
            if not alive:
                logger.warning("Bail perdu pour le job %s ; le résultat ne sera pas validé.", job["id"])
                return
        except Exception:
            logger.exception("Échec du heartbeat du job %s", job["id"])


def _checkpoint_message(mission_id: str) -> str | None:
    """Récupère la réponse finale persistée par LangGraph après un crash du worker."""
    settings = get_settings()
    with mission_checkpointer(settings.database_url) as checkpointer:
        snapshot = checkpointer.get_tuple({"configurable": {"thread_id": str(mission_id)}})
    if snapshot is None:
        return None
    values = (snapshot.checkpoint or {}).get("channel_values") or {}
    message = values.get("message")
    return message if isinstance(message, str) and message.strip() else None


def _recover_terminal_message(conn, job: dict, status: str) -> None:
    """Répare la fenêtre crash entre la finalisation LangGraph et l'écriture du chat."""
    if status not in {"completed", "waiting_approval"}:
        return
    row = conn.execute(
        "select conversation_id from public.missions where id=%s and organization_id=%s",
        (job["mission_id"], job["organization_id"]),
    ).fetchone()
    if not row or not row["conversation_id"]:
        return
    message = _checkpoint_message(str(job["mission_id"]))
    if not message:
        raise RuntimeError("Mission finalisée, mais réponse ATLAS absente du checkpoint ; récupération impossible.")
    existing = conn.execute(
        """select 1 from public.messages
           where organization_id=%s and conversation_id=%s
             and role='assistant' and agent_key='atlas' and content=%s
           limit 1""",
        (job["organization_id"], row["conversation_id"], message),
    ).fetchone()
    if existing is None:
        conn.execute(
            """insert into public.messages (organization_id, conversation_id, role, agent_key, content)
               values (%s, %s, 'assistant', 'atlas', %s)""",
            (job["organization_id"], row["conversation_id"], message),
        )


def _ensure_mission_execution_finished(result: dict) -> None:
    """N'acquitte jamais un job si le graphe a laissé la mission active."""
    status = (result.get("mission") or {}).get("status")
    accepted = {"completed", "failed", "cancelled", "paused", "waiting_approval"}
    if status not in accepted:
        raise RuntimeError(
            "Le worker a terminé son appel sans statut final de mission "
            f"(statut reçu : {status or 'absent'}). Le job sera retenté au lieu d'être acquitté."
        )


def process_claimed_job(conn, job: dict, worker_id: str, llm=None) -> None:
    """Exécute le graphe et ne valide le job que si son bail est toujours détenu."""
    mission_state = conn.execute(
        "select status from public.missions where id=%s and organization_id=%s",
        (job["mission_id"], job["organization_id"]),
    ).fetchone()
    if mission_state is None:
        raise RuntimeError("La mission associée au job n'existe plus.")
    if mission_state["status"] in {"completed", "failed", "cancelled", "waiting_approval"}:
        _recover_terminal_message(conn, job, mission_state["status"])
        if not mission_queue.complete_job(conn, job["id"], worker_id, job["lease_generation"]):
            raise RuntimeError("Le bail du job a changé avant son acquittement.")
        return

    identity = conn.execute(
        """
        select u.email, m.role, m.status as membership_status
        from auth.users u
        join public.memberships m on m.user_id = u.id
        where u.id = %s and m.organization_id = %s
        """,
        (job["created_by"], job["organization_id"]),
    ).fetchone()
    if identity is None or identity["membership_status"] != "active":
        raise RuntimeError("Le créateur de la mission n'est plus membre actif de l'organisation.")
    actor = AuthUser(id=UUID(str(job["created_by"])), email=identity["email"])
    result = resume_mission(
        conn,
        organization_id=UUID(str(job["organization_id"])),
        actor=actor,
        actor_role=Role(identity["role"]),
        mission_id=UUID(str(job["mission_id"])),
        llm=llm if llm is not None else _llm(job),
    )
    # Ne pas marquer le job comme terminé si LangGraph laisse la mission running.
    # Le worker réessaiera avec les tâches persistées ; après les tentatives bornées,
    # fail_job place la mission en pause au lieu de la laisser active indéfiniment.
    _ensure_mission_execution_finished(result)
    conversation_id = result["mission"].get("conversation_id")
    if conversation_id:
        conn.execute(
            """
            insert into public.messages (organization_id, conversation_id, role, agent_key, content)
            values (%s, %s, 'assistant', 'atlas', %s)
            """,
            (job["organization_id"], conversation_id, result["message"]),
        )
    # Keep the assistant message and queue acknowledgement in the same transaction.
    # If the worker crashes before commit, both roll back and the retry cannot duplicate
    # the final assistant message.
    if not mission_queue.complete_job(conn, job["id"], worker_id, job["lease_generation"]):
        raise RuntimeError("Le bail du job a changé pendant l'exécution ; résultat non validé.")


def run_worker() -> None:
    worker_id = os.getenv("MISSION_WORKER_ID") or f"harmonia-{os.getpid()}"
    stopping = threading.Event()

    def request_stop(*_):
        logger.info("Arrêt demandé ; aucun nouveau job ne sera réclamé.")
        stopping.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    logger.info("Worker de missions démarré (%s).", worker_id)

    while not stopping.is_set():
        try:
            with _connect() as claim_conn:
                job = mission_queue.claim_next_job(claim_conn, worker_id, LEASE_SECONDS)
            if job is None:
                stopping.wait(POLL_SECONDS)
                continue

            logger.info("Job %s réclamé (tentative %s/%s).", job["id"], job["attempt_count"], job["max_attempts"])
            heartbeat_stop = threading.Event()
            heartbeat_thread = threading.Thread(
                target=_heartbeat_loop, args=(job, worker_id, heartbeat_stop), daemon=True
            )
            heartbeat_thread.start()
            try:
                with _connect() as work_conn:
                    process_claimed_job(work_conn, job, worker_id)
            except Exception as exc:
                logger.exception("Échec du job %s (%s).", job["id"], type(exc).__name__)
                delay = min(300, 2 ** min(int(job["attempt_count"]), 8))
                with _connect() as fail_conn:
                    mission_queue.fail_job(
                        fail_conn, job, worker_id, f"{type(exc).__name__}: {exc}",
                        retry_delay_seconds=delay,
                    )
            finally:
                heartbeat_stop.set()
                heartbeat_thread.join(timeout=5)
        except Exception:
            logger.exception("Erreur de boucle du worker.")
            stopping.wait(POLL_SECONDS)

    logger.info("Worker de missions arrêté proprement.")


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    run_worker()
