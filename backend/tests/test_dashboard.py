"""Tests du tableau de bord de management multi-tenant."""
from tests.test_api import _org_setup


def _mission(api, organization_id, owner_id, title, status):
    return api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status)
        values (%s, %s, %s, %s, %s)
        returning id
        """,
        (organization_id, owner_id, title, title, status),
    ).fetchone()["id"]


def _task(api, organization_id, mission_id, position, title, status, priority="normal", due_sql=None):
    if due_sql == "overdue":
        due_expression = "now() - interval '1 day'"
    elif due_sql == "soon":
        due_expression = "now() + interval '3 days'"
    else:
        due_expression = "null"
    return api.db.execute(
        f"""
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status, priority, due_at)
        values (%s, %s, %s, 'analyst', %s, %s, %s, {due_expression})
        returning id
        """,
        (organization_id, mission_id, position, title, status, priority),
    ).fetchone()["id"]


def test_dashboard_aggregates_work_deadlines_and_approvals_without_cross_tenant_data(api, people):
    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]
    approver_id, _ = people["approver"]

    active = _mission(api, organization_id, owner_id, "Mission active", "running")
    waiting = _mission(api, organization_id, owner_id, "Mission à valider", "waiting_approval")
    paused = _mission(api, organization_id, owner_id, "Mission en pause", "paused")
    failed = _mission(api, organization_id, owner_id, "Mission échouée", "failed")
    completed = _mission(api, organization_id, owner_id, "Mission terminée", "completed")

    overdue_task = _task(api, organization_id, active, 0, "Tâche en retard", "queued", "urgent", "overdue")
    _task(api, organization_id, active, 1, "Échéance proche", "running", "high", "soon")
    waiting_task = _task(api, organization_id, waiting, 0, "Décision attendue", "waiting_approval")
    _task(api, organization_id, completed, 0, "Tâche terminée", "completed")

    api.db.execute(
        """
        insert into public.approvals (organization_id, task_id, requested_by, action_summary)
        values (%s, %s, %s, 'Valider la proposition')
        """,
        (organization_id, waiting_task, member_id),
    )

    # Une autre organisation ne doit jamais entrer dans les agrégats.
    other_org_response = api.as_user(owner_id, owner_email).post(
        "/api/v1/organizations", json={"name": "Autre entreprise"}
    )
    assert other_org_response.status_code == 201, other_org_response.text
    other_org_id = other_org_response.json()["id"]
    _mission(api, other_org_id, owner_id, "Mission étrangère", "running")

    member_dashboard = api.as_user(member_id, member_email).get(
        f"/api/v1/organizations/{organization_id}/dashboard"
    )
    assert member_dashboard.status_code == 200, member_dashboard.text
    data = member_dashboard.json()
    assert data["metrics"] == {
        "active_missions": 1,
        "waiting_approval_missions": 1,
        "blocked_missions": 2,
        "blocked_tasks": 0,
        "completed_missions_30d": 1,
        "open_tasks": 3,
        "overdue_tasks": 1,
        "due_soon_tasks": 1,
        "pending_approvals": 1,
    }
    assert {mission["title"] for mission in data["recent_missions"]} == {
        "Mission active", "Mission à valider", "Mission en pause",
        "Mission échouée", "Mission terminée",
    }
    assert all(mission["title"] != "Mission étrangère" for mission in data["recent_missions"])
    assert data["upcoming_tasks"][0]["id"] == str(overdue_task)
    assert data["upcoming_tasks"][0]["priority"] == "urgent"
    assert data["recent_activity"]
    assert all(item["kind"] == "task" for item in data["recent_activity"])
    assert all("payload" not in item for item in data["recent_activity"])

    # Le propriétaire dispose du journal d'audit, contrairement au collaborateur.
    api.db.execute(
        """
        insert into public.audit_logs (organization_id, actor_id, event_type, payload)
        values (%s, %s, 'dashboard.test_event', '{"status":"verified"}'::jsonb)
        """,
        (organization_id, approver_id),
    )
    owner_dashboard = api.as_user(owner_id, owner_email).get(
        f"/api/v1/organizations/{organization_id}/dashboard"
    )
    assert owner_dashboard.status_code == 200, owner_dashboard.text
    owner_activity = owner_dashboard.json()["recent_activity"]
    assert owner_activity[0]["event_type"] == "dashboard.test_event"
    assert owner_activity[0]["payload"]["status"] == "verified"
