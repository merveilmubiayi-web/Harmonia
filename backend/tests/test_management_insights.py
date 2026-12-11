"""Tests d'ATLAS connecté aux données réelles de management."""
from app.orchestrator.planner import build_plan
from app.services.management_insights import is_management_question
from app.orchestrator import graph
from app.auth import AuthUser
from tests.test_api import _org_setup


def test_management_intent_detection_does_not_capture_unrelated_missions():
    assert is_management_question("Quel est l'état des missions en retard ?")
    assert is_management_question("Fais le bilan de l'activité de l'équipe.")
    assert is_management_question("Quelles validations sont encore en attente ?")
    assert not is_management_question("Crée une mission pour préparer un devis.")
    assert not is_management_question("Trouve les offres d'emploi disponibles.")
    assert not is_management_question("Rédige un e-mail pour l'équipe commerciale.")
    assert not is_management_question("Vérifie la validation du CV de ce candidat.")
    assert not is_management_question("Améliore les performances du site web.")


def test_management_questions_use_analyst_route_without_planner_guessing():
    class PlannerMustNotRun:
        def complete_json(self, **kwargs):
            raise AssertionError("La route management doit être déterministe.")

    tasks, mode = build_plan("Fais le bilan de l'activité de l'entreprise.", PlannerMustNotRun())
    assert mode == "regle:management"
    assert tasks[0].agent_key == "analyst"
    assert tasks[0].action == "read"


def test_atlas_receives_live_tenant_scoped_management_snapshot(api, people, monkeypatch):
    organization_id, conversation_id = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]

    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status)
        values (%s, %s, 'Campagne de vente', 'Suivre les prospects', 'running')
        returning id
        """,
        (organization_id, owner_id),
    ).fetchone()["id"]
    task_id = api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status, priority, due_at, assigned_to)
        values (%s, %s, 0, 'business', 'Relancer les prospects', 'queued', 'high',
                now() - interval '1 day', %s)
        returning id
        """,
        (organization_id, mission_id, member_id),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.approvals (organization_id, task_id, requested_by, action_summary)
        values (%s, %s, %s, 'Valider le message commercial')
        """,
        (organization_id, task_id, owner_id),
    )

    # Une mission d'une autre organisation ne doit jamais être injectée dans le contexte.
    other_org = api.as_user(owner_id, owner_email).post(
        "/api/v1/organizations", json={"name": "Autre organisation"}
    )
    assert other_org.status_code == 201, other_org.text
    other_org_id = other_org.json()["id"]
    other_mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status)
        values (%s, %s, 'Mission confidentielle', 'Données étrangères', 'running')
        returning id
        """,
        (other_org_id, owner_id),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status)
        values (%s, %s, 0, 'analyst', 'SECRET OTHER TENANT TASK', 'queued')
        """,
        (other_org_id, other_mission_id),
    )

    captured = []
    original_run_agent = graph.run_agent

    def capture_management_instruction(agent_key, instruction, previous, llm, original_request):
        if agent_key == "analyst":
            captured.append(instruction)
        return original_run_agent(agent_key, instruction, previous, llm, original_request)

    monkeypatch.setattr(graph, "run_agent", capture_management_instruction)
    monkeypatch.setenv("ATLAS_CONVERSATION_MODE_ENABLED", "true")
    response = api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages",
        json={"content": "Fais le bilan de l'activité de l'entreprise : missions en retard, validations en attente et charge de l'équipe."},
    )
    assert response.status_code == 201, response.text
    assert response.json()["planner_mode"] == "regle:management"
    assert captured
    instruction = captured[0]
    assert "[DONNÉES DE MANAGEMENT VÉRIFIÉES" in instruction
    assert '"overdue_tasks": 1' in instruction
    assert '"pending_approvals": 1' in instruction
    assert '"tasks_created_30d": 1' in instruction
    assert '"priority": "high"' in instruction
    assert "Relancer les prospects" in instruction
    assert member_email not in instruction
    assert "SECRET OTHER TENANT TASK" not in instruction
    assert "[CONTEXTE PROFESSIONNEL PRIVÉ" not in instruction
    assert "N'invente jamais chiffre d'affaires" in instruction



def test_resumed_management_mission_is_excluded_from_its_own_snapshot(api, people):
    from app.services.management_insights import get_management_context

    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, _ = people["member"]
    mission_id = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status)
        values (%s, %s, 'Mission bilan', 'Bilan opérationnel', 'running')
        returning id
        """,
        (organization_id, owner_id),
    ).fetchone()["id"]
    task_id = api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status,
           priority, due_at, assigned_to)
        values (%s, %s, 0, 'analyst', 'Analyse du bilan', 'queued',
                'urgent', now() - interval '1 day', %s)
        returning id
        """,
        (organization_id, mission_id, member_id),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.approvals (organization_id, task_id, requested_by, action_summary)
        values (%s, %s, %s, 'Décision interne')
        """,
        (organization_id, task_id, owner_id),
    )

    snapshot = get_management_context(
        api.db, AuthUser(id=owner_id, email=owner_email), organization_id,
        exclude_mission_id=mission_id,
    )
    assert snapshot["metrics"]["active_missions"] == 0
    assert snapshot["metrics"]["open_tasks"] == 0
    assert snapshot["metrics"]["overdue_tasks"] == 0
    assert snapshot["metrics"]["pending_approvals"] == 0
    assert snapshot["metrics"]["tasks_created_30d"] == 0
    assert snapshot["recent_missions"] == []
    assert snapshot["upcoming_and_overdue_tasks"] == []
    assert all(person["assigned_task_count"] == 0 for person in snapshot["team_workload"])


def test_management_snapshot_excludes_waiting_approval_and_terminal_blockers_correctly(api, people):
    from app.services.management_insights import get_management_context

    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, _ = people["member"]

    own_mission = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status, responsible_user_id)
        values (%s, %s, 'Bilan en validation', 'Analyse de management', 'waiting_approval', %s)
        returning id
        """,
        (organization_id, owner_id, member_id),
    ).fetchone()["id"]
    waiting_task = api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status,
           assigned_to, due_at, blocked_reason, blocked_at)
        values (%s, %s, 0, 'analyst', 'Validation du bilan', 'waiting_approval',
                %s, now() - interval '1 day', 'Validation requise', now())
        returning id
        """,
        (organization_id, own_mission, member_id),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.approvals (organization_id, task_id, requested_by, action_summary)
        values (%s, %s, %s, 'Valider le bilan')
        """,
        (organization_id, waiting_task, owner_id),
    )
    # Un blocage historique sur une tâche terminée ne doit pas être soustrait
    # du workload actif.
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status,
           assigned_to, blocked_reason, blocked_at)
        values (%s, %s, 1, 'analyst', 'Ancien blocage clos', 'completed',
                %s, 'Ancien blocage', now())
        """,
        (organization_id, own_mission, member_id),
    )

    other_mission = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status)
        values (%s, %s, 'Mission active distincte', 'Continuer le travail', 'running')
        returning id
        """,
        (organization_id, owner_id),
    ).fetchone()["id"]
    api.db.execute(
        """
        insert into public.tasks
          (organization_id, mission_id, position, agent_key, title, status,
           assigned_to, blocked_reason, blocked_at)
        values (%s, %s, 0, 'business', 'Blocage actif distinct', 'queued',
                %s, 'Attente fournisseur', now())
        """,
        (organization_id, other_mission, member_id),
    )

    snapshot = get_management_context(
        api.db, AuthUser(id=owner_id, email=owner_email), organization_id,
        exclude_mission_id=own_mission,
    )
    metrics = snapshot["metrics"]
    assert metrics["active_missions"] == 1
    assert metrics["waiting_approval_missions"] == 0
    assert metrics["blocked_missions"] == 0
    assert metrics["open_tasks"] == 1
    assert metrics["overdue_tasks"] == 0
    assert metrics["blocked_tasks"] == 1
    assert metrics["pending_approvals"] == 0
    member_workload = next(
        person for person in snapshot["team_workload"]
        if person["assigned_task_count"] == 1
    )
    assert member_workload["overdue_task_count"] == 0
    assert member_workload["blocked_task_count"] == 1
    assert member_workload["responsible_mission_count"] == 0
    assert all(task["title"] != "Validation du bilan" for task in snapshot["active_tasks"])


def test_management_snapshot_excludes_paused_mission_from_blocked_mission_count(api, people):
    from app.services.management_insights import get_management_context

    organization_id, _ = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    paused_mission = api.db.execute(
        """
        insert into public.missions
          (organization_id, created_by, title, objective, status)
        values (%s, %s, 'Mission suspendue', 'Reprise ultérieure', 'paused')
        returning id
        """,
        (organization_id, owner_id),
    ).fetchone()["id"]

    snapshot = get_management_context(
        api.db, AuthUser(id=owner_id, email=owner_email), organization_id,
        exclude_mission_id=paused_mission,
    )
    assert snapshot["metrics"]["active_missions"] == 0
    assert snapshot["metrics"]["blocked_missions"] == 0
