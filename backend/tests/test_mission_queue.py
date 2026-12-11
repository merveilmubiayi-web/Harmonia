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
