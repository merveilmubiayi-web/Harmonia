"""Tests d'intégration de la file PostgreSQL durable des missions."""
from app.services import mission_queue, missions as mission_db
from tests.test_api import _org_setup
import threading

import psycopg
from psycopg.rows import dict_row


def test_mission_queue_claim_heartbeat_and_fencing(api, people):
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission file', 'Tester la file', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()
    mission_id = mission["id"]
    queued = mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id, created_by=owner_id
    )
    assert queued["status"] == "queued"

    first = mission_queue.claim_next_job(api.db, "worker-a", lease_seconds=60)
    assert first is not None
    assert first["mission_id"] == mission_id
    assert first["attempt_count"] == 1
    first_generation = first["lease_generation"]

    assert mission_queue.heartbeat(api.db, first["id"], "worker-a", first_generation, 60)
    assert not mission_queue.heartbeat(api.db, first["id"], "worker-b", first_generation, 60)
    assert not mission_queue.complete_job(api.db, first["id"], "worker-b", first_generation)

    assert mission_queue.complete_job(api.db, first["id"], "worker-a", first_generation)
    assert api.db.execute(
        "select status from public.mission_jobs where mission_id=%s", (mission_id,)
    ).fetchone()["status"] == "completed"


def test_enqueue_is_idempotent_while_job_is_queued_or_running(api, people):
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission idempotente', 'Ne pas dupliquer', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()["id"]
    first = mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id, created_by=owner_id
    )
    second = mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id, created_by=owner_id
    )
    assert first["id"] == second["id"]
    assert api.db.execute(
        "select count(*) as total from public.mission_jobs where mission_id=%s",
        (mission_id,),
    ).fetchone()["total"] == 1



def test_queue_persists_selected_model_and_reasoning_effort(api, people):
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission modèle', 'Tester le modèle choisi', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()["id"]

    mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id,
        created_by=owner_id, model_id="anthropic/claude-sonnet-4",
        reasoning_effort="high",
    )
    job = mission_queue.claim_next_job(api.db, "model-worker", lease_seconds=60)
    assert job is not None
    assert job["model_id"] == "anthropic/claude-sonnet-4"
    assert job["reasoning_effort"] == "high"


def test_worker_executes_queued_mission_and_acknowledges_job(api, people):
    from app.mission_worker import process_claimed_job
    from tests.test_mission_planning_recovery import RecoveryLLM

    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission worker', 'Analyse les ventes du trimestre', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()["id"]
    mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id, created_by=owner_id
    )
    job = mission_queue.claim_next_job(api.db, "integration-worker", lease_seconds=60)
    assert job is not None

    process_claimed_job(api.db, job, "integration-worker", llm=RecoveryLLM())

    assert api.db.execute(
        "select status from public.missions where id=%s", (mission_id,)
    ).fetchone()["status"] == "completed"
    assert api.db.execute(
        "select status from public.mission_jobs where id=%s", (job["id"],)
    ).fetchone()["status"] == "completed"
    assert api.db.execute(
        "select count(*) as total from public.messages where conversation_id=%s and role='assistant'",
        (conversation_id,),
    ).fetchone()["total"] == 1



def test_two_workers_cannot_claim_the_same_queued_job(api, people, migrated_db_url):
    """Deux connexions concurrentes ne doivent jamais recevoir le même job."""
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission concurrence', 'Un seul worker', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()["id"]
    mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id, created_by=owner_id
    )

    barrier = threading.Barrier(2, timeout=5)
    claimed = []
    errors = []

    def claim(worker_id):
        try:
            with psycopg.connect(migrated_db_url, row_factory=dict_row, autocommit=True) as conn:
                barrier.wait()
                job = mission_queue.claim_next_job(conn, worker_id, lease_seconds=60)
                claimed.append((worker_id, job))
        except Exception as exc:
            errors.append(exc)

    workers = [
        threading.Thread(target=claim, args=("worker-a",)),
        threading.Thread(target=claim, args=("worker-b",)),
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=10)
        assert not worker.is_alive(), "un worker est resté bloqué pendant la réclamation"

    assert errors == []
    winners = [(worker_id, job) for worker_id, job in claimed if job is not None]
    assert len(winners) == 1
    assert winners[0][1]["mission_id"] == mission_id
    assert sum(job is None for _, job in claimed) == 1


def test_reclaimed_job_fences_off_previous_worker(api, people):
    """Après expiration du bail, l'ancien worker ne peut plus battre ni acquitter."""
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission fencing', 'Ancien worker obsolète', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()["id"]
    mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id, created_by=owner_id
    )

    old_job = mission_queue.claim_next_job(api.db, "worker-old", lease_seconds=60)
    assert old_job is not None
    api.db.execute(
        "update public.mission_jobs set lease_expires_at = clock_timestamp() - interval '1 second' where id=%s",
        (old_job["id"],),
    )
    new_job = mission_queue.claim_next_job(api.db, "worker-new", lease_seconds=60)
    assert new_job is not None
    assert new_job["id"] == old_job["id"]
    assert new_job["lease_generation"] > old_job["lease_generation"]

    assert not mission_queue.heartbeat(
        api.db, old_job["id"], "worker-old", old_job["lease_generation"], 60
    )
    assert not mission_queue.complete_job(
        api.db, old_job["id"], "worker-old", old_job["lease_generation"]
    )
    assert mission_queue.complete_job(
        api.db, new_job["id"], "worker-new", new_job["lease_generation"]
    )


def test_exhausted_worker_attempts_fail_mission_and_close_open_tasks(api, people):
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission épuisée', 'Tester les états terminaux', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()["id"]
    for position, status in enumerate(("running", "queued")):
        mission_db.insert_task(
            api.db, organization_id=organization_id, mission_id=mission_id,
            position=position, agent_key="analyst", title=f"Tâche {position}",
            instruction="test", action="read", status=status,
        )
    mission_queue.enqueue_mission(
        api.db, mission_id=mission_id, organization_id=organization_id, created_by=owner_id
    )
    api.db.execute("update public.mission_jobs set max_attempts=1 where mission_id=%s", (mission_id,))
    job = mission_queue.claim_next_job(api.db, "failing-worker", lease_seconds=60)
    assert job is not None

    assert mission_queue.fail_job(
        api.db, job, "failing-worker", "RuntimeError: test failure", retry_delay_seconds=0
    )

    assert api.db.execute(
        "select status from public.missions where id=%s", (mission_id,)
    ).fetchone()["status"] == "failed"
    statuses = api.db.execute(
        "select status from public.tasks where mission_id=%s order by position", (mission_id,)
    ).fetchall()
    assert [task["status"] for task in statuses] == ["failed", "failed"]
    outputs = api.db.execute(
        "select output from public.tasks where mission_id=%s", (mission_id,)
    ).fetchall()
    assert all(item["output"]["category"] == "worker_exhausted" for item in outputs)


def test_unexpected_execution_error_closes_running_mission_and_tasks(api, people):
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, _ = people["owner"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, conversation_id, created_by, title, objective, status)
        values (%s, %s, %s, 'Mission erreur', 'Tester la clôture', 'running')
        returning id
        """,
        (organization_id, conversation_id, owner_id),
    ).fetchone()["id"]
    mission_db.insert_task(
        api.db, organization_id=organization_id, mission_id=mission_id,
        position=0, agent_key="analyst", title="Analyse",
        instruction="test", action="read", status="running",
    )

    mission_db.fail_active_execution(
        api.db, mission_id=mission_id, category="mission_execution_error",
        message="Une erreur interne a interrompu l'exécution.",
    )
    api.db.commit()

    assert api.db.execute(
        "select status from public.missions where id=%s", (mission_id,)
    ).fetchone()["status"] == "failed"
    task = api.db.execute(
        "select status, output from public.tasks where mission_id=%s", (mission_id,)
    ).fetchone()
    assert task["status"] == "failed"
    assert task["output"]["category"] == "mission_execution_error"
