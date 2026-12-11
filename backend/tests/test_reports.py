"""Tests des rapports hebdomadaires et mensuels de management."""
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


def test_weekly_report_aggregates_results_team_and_recommendations(api, people):
    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]

    active = _mission(api, organization_id, owner_id, "Campagne active", "running")
    completed_mission = _mission(api, organization_id, owner_id, "Campagne terminée", "completed")
    failed_mission = _mission(api, organization_id, owner_id, "Campagne en échec", "failed")

    completed_task = api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status, assigned_to)
        values (%s, %s, 0, 'analyst', 'Analyse terminée', 'completed', %s)
        returning id
        """,
        (organization_id, completed_mission, member_id),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status)
        values (%s, %s, 0, 'analyst', 'Analyse échouée', 'failed')
        """,
        (organization_id, failed_mission),
    )
    overdue_task = api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status, priority, due_at)
        values (%s, %s, 0, 'business', 'Tâche en retard', 'queued', 'urgent',
                now() - interval '2 days')
        returning id
        """,
        (organization_id, active),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status,
           priority, assigned_to, blocked_reason, blocked_at)
        values (%s, %s, 1, 'business', 'Tâche bloquée', 'queued',
                'high', %s, 'Accès fournisseur manquant', now())
        """,
        (organization_id, active, member_id),
    )
    api.db.execute(
        """
        insert into public.approvals (organization_id, task_id, requested_by, action_summary)
        values (%s, %s, %s, 'Valider le plan commercial')
        """,
        (organization_id, overdue_task, owner_id),
    )
    api.db.execute(
        """
        insert into public.audit_logs (organization_id, actor_id, event_type, payload)
        values (%s, %s, 'report.test_event', '{"secret":"must not be exported"}'::jsonb)
        """,
        (organization_id, owner_id),
    )

    # Une activité d'une autre organisation ne doit pas contaminer le rapport.
    other_org = api.as_user(owner_id, owner_email).post(
        "/api/v1/organizations", json={"name": "Rapport isolé"}
    )
    assert other_org.status_code == 201, other_org.text
    foreign_org_id = other_org.json()["id"]
    foreign_mission = _mission(api, foreign_org_id, owner_id, "Mission étrangère", "running")
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status)
        values (%s, %s, 0, 'analyst', 'SECRET OTHER TENANT REPORT', 'queued')
        """,
        (foreign_org_id, foreign_mission),
    )

    response = api.as_user(owner_id, owner_email).get(
        f"/api/v1/organizations/{organization_id}/reports?period=week"
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["period"]["type"] == "week"
    assert report["period"]["label"] == "7 derniers jours"
    assert report["metrics"] == {
        "missions_created": 3,
        "missions_completed": 1,
        "missions_failed": 1,
        "tasks_created": 4,
        "tasks_completed": 1,
        "tasks_failed": 1,
        "open_tasks": 2,
        "overdue_tasks": 1,
        "blocked_tasks": 1,
        "pending_approvals": 1,
        "task_resolution_rate_pct": 50.0,
    }
    business_agent = next(agent for agent in report["by_agent"] if agent["agent_key"] == "business")
    assert business_agent["created"] == 2
    assert business_agent["active"] == 2
    assert business_agent["overdue"] == 1
    assert business_agent["blocked"] == 1
    member = next(person for person in report["by_member"] if person["completed_tasks"] == 1)
    assert member["active_tasks"] == 1
    assert member["blocked_tasks"] == 1
    assert "Tâche en retard" in {task["title"] for task in report["overdue_tasks"]}
    assert "Tâche bloquée" in {task["title"] for task in report["blocked_tasks"]}
    assert {item["priority"] for item in report["recommendations"]} >= {"high", "medium"}
    assert report["activity"][0]["type"] == "report.test_event"
    assert "payload" not in report["activity"][0]
    assert "SECRET OTHER TENANT REPORT" not in str(report)
    assert member_email not in str(report)

    member_report = api.as_user(member_id, member_email).get(
        f"/api/v1/organizations/{organization_id}/reports?period=week"
    )
    assert member_report.status_code == 200, member_report.text
    assert all(item["type"] != "report.test_event" for item in member_report.json()["activity"])
    assert all("payload" not in item for item in member_report.json()["activity"])


def test_monthly_report_and_invalid_period(api, people):
    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]

    monthly = api.as_user(owner_id, owner_email).get(
        f"/api/v1/organizations/{organization_id}/reports?period=month"
    )
    assert monthly.status_code == 200, monthly.text
    assert monthly.json()["period"]["label"] == "30 derniers jours"

    invalid = api.as_user(owner_id, owner_email).get(
        f"/api/v1/organizations/{organization_id}/reports?period=year"
    )
    assert invalid.status_code == 422
