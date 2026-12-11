"""Tests d'intégration de la file PostgreSQL durable des missions."""
from app.services import mission_queue
from tests.test_api import _org_setup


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
