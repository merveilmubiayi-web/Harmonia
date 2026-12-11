import pytest
from psycopg.errors import CheckViolation

"""Tests de gestion opérationnelle et de contrôle d'accès."""
from tests.test_api import _org_setup


def test_owner_can_assign_prioritize_schedule_and_block_task(api, people):
    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]
    outsider_id, outsider_email = people["outsider"]

    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status)
        values (%s, %s, 'Mission équipe', 'Suivi opérationnel', 'running')
        returning id
        """,
        (organization_id, owner_id),
    ).fetchone()["id"]
    task_id = api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status)
        values (%s, %s, 0, 'analyst', 'Analyser les résultats', 'queued')
        returning id
        """,
        (organization_id, mission_id),
    ).fetchone()["id"]

    # Un ancien blocage sur une tâche terminée ne doit plus gonfler la charge active.
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status, assigned_to, blocked_reason, blocked_at)
        values (%s, %s, 1, 'analyst', 'Tâche clôturée', 'completed', %s, 'Ancien blocage', now())
        """,
        (organization_id, mission_id, member_id),
    )

    task_url = f"/api/v1/organizations/{organization_id}/tasks/{task_id}/management"
    patch = {
        "assigned_to": str(member_id),
        "priority": "urgent",
        "due_at": "2026-12-15T10:30:00+01:00",
        "blocked_reason": "Données financières manquantes",
    }
    updated = api.as_user(owner_id, owner_email).patch(task_url, json=patch)
    assert updated.status_code == 200, updated.text
    task = updated.json()
    assert task["assigned_to"] == str(member_id)
    assert task["priority"] == "urgent"
    assert task["due_at"].startswith("2026-12-15T09:30:00")
    assert task["blocked_reason"] == "Données financières manquantes"
    assert task["blocked_at"] is not None
    assert task["status"] == "queued"
    assert api.db.execute("select status from public.missions where id=%s", (mission_id,)).fetchone()["status"] == "paused"

    mission_url = f"/api/v1/organizations/{organization_id}/missions/{mission_id}/management"
    assigned_mission = api.as_user(owner_id, owner_email).patch(
        mission_url, json={"responsible_user_id": str(member_id)}
    )
    assert assigned_mission.status_code == 200, assigned_mission.text
    assert assigned_mission.json()["responsible_user_id"] == str(member_id)

    operations = api.as_user(member_id, member_email).get(
        f"/api/v1/organizations/{organization_id}/operations"
    )
    assert operations.status_code == 200, operations.text
    body = operations.json()
    member = next(person for person in body["team"] if person["user_id"] == str(member_id))
    assert member["assigned_task_count"] == 1
    assert member["blocked_task_count"] == 1
    assert member["assigned_task_count"] == 1
    assert member["responsible_mission_count"] == 1
    assert body["tasks"][0]["blocked_reason"] == "Données financières manquantes"
    assert all(task["title"] != "Tâche clôturée" for task in body["tasks"])
    assert body["missions"][0]["responsible_user_id"] == str(member_id)

    # Un collaborateur peut consulter le suivi mais ne peut pas modifier les opérations.
    forbidden = api.as_user(member_id, member_email).patch(task_url, json={"priority": "low"})
    assert forbidden.status_code == 403

    # Une personne extérieure à l'organisation ne peut jamais être affectée.
    invalid = api.as_user(owner_id, owner_email).patch(task_url, json={"assigned_to": str(outsider_id)})
    assert invalid.status_code == 422

    # Defense in depth: direct SQL writes must also reject cross-tenant assignees.
    with pytest.raises(CheckViolation):
        with api.db.transaction():
            api.db.execute(
                "update public.tasks set assigned_to=%s where id=%s and organization_id=%s",
                (outsider_id, task_id, organization_id),
            )

    with pytest.raises(CheckViolation):
        with api.db.transaction():
            api.db.execute(
                "update public.missions set responsible_user_id=%s where id=%s and organization_id=%s",
                (outsider_id, mission_id, organization_id),
            )

    # Les champs explicitement null permettent de lever un blocage et d'effacer l'échéance.
    cleared = api.as_user(owner_id, owner_email).patch(
        task_url,
        json={"assigned_to": None, "due_at": None, "blocked_reason": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["assigned_to"] is None
    assert cleared.json()["due_at"] is None
    assert cleared.json()["blocked_reason"] is None
    assert cleared.json()["blocked_at"] is None
    assert api.db.execute("select status from public.missions where id=%s", (mission_id,)).fetchone()["status"] == "paused"

    # La levée du blocage ne relance pas silencieusement le travail : la mission reste en pause.


def test_operations_cannot_be_read_or_changed_across_organizations(api, people):
    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    outsider_id, outsider_email = people["outsider"]

    response = api.as_user(owner_id, owner_email).post(
        "/api/v1/organizations", json={"name": "Espace isolé"}
    )
    assert response.status_code == 201, response.text
    foreign_org_id = response.json()["id"]

    forbidden_read = api.as_user(outsider_id, outsider_email).get(
        f"/api/v1/organizations/{organization_id}/operations"
    )
    assert forbidden_read.status_code == 404

    forbidden_dashboard = api.as_user(outsider_id, outsider_email).get(
        f"/api/v1/organizations/{organization_id}/dashboard"
    )
    assert forbidden_dashboard.status_code == 404



def test_member_with_active_assignments_cannot_be_suspended_until_reassigned(api, people):
    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]

    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, responsible_user_id, title, objective, status)
        values (%s, %s, %s, 'Mission attribuée', 'Suivi de projet', 'running')
        returning id
        """,
        (organization_id, owner_id, member_id),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status, assigned_to)
        values (%s, %s, 0, 'analyst', 'Tâche attribuée', 'queued', %s)
        """,
        (organization_id, mission_id, member_id),
    )

    member_url = f"/api/v1/organizations/{organization_id}/members/{member_id}"
    blocked = api.as_user(owner_id, owner_email).patch(member_url, json={"status": "suspended"})
    assert blocked.status_code == 409, blocked.text
    assert "Réaffectez d'abord" in blocked.json()["detail"]

    # Après réaffectation explicite, la suspension peut être effectuée.
    api.db.execute(
        "update public.missions set responsible_user_id=%s where id=%s",
        (owner_id, mission_id),
    )
    api.db.execute(
        "update public.tasks set assigned_to=%s where mission_id=%s",
        (owner_id, mission_id),
    )
    suspended = api.as_user(owner_id, owner_email).patch(member_url, json={"status": "suspended"})
    assert suspended.status_code == 200, suspended.text
    assert suspended.json()["status"] == "suspended"

    # Le membre suspendu ne peut plus accéder à l'organisation.
    forbidden = api.as_user(member_id, member_email).get(
        f"/api/v1/organizations/{organization_id}/operations"
    )
    assert forbidden.status_code == 404
