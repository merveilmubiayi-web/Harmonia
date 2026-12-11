"""Reprise d'une mission après validation humaine persistée."""

from tests.test_concurrency import _start_mission_with_one_pending_approval


def test_approved_mission_resumes_after_process_stops_before_graph_resume(api, people):
    """La décision approuvée est durable même si le processus tombe avant resume_mission.

    On simule le point de crash après le commit de l'approbation, mais avant l'appel
    au graphe. Une reprise explicite doit consommer la décision déjà enregistrée,
    poursuivre les tâches restantes et conserver l'identifiant de mission.
    """
    organization_id, approval_id = _start_mission_with_one_pending_approval(api, people)
    approver_id, approver_email = people["approver"]

    approval = api.db.execute(
        """
        select t.mission_id, t.id as task_id
        from public.approvals a
        join public.tasks t on t.id = a.task_id
        where a.id = %s and a.organization_id = %s
        """,
        (approval_id, organization_id),
    ).fetchone()
    assert approval is not None
    mission_id = str(approval["mission_id"])

    # État durable identique à celui laissé par decide_approval après son commit.
    api.db.execute(
        """
        update public.approvals
        set status = 'approved', decided_by = %s, decided_at = now(),
            decision_note = 'Validation enregistrée avant interruption'
        where id = %s and organization_id = %s and status = 'pending'
        """,
        (approver_id, approval_id, organization_id),
    )

    resumed = api.as_user(approver_id, approver_email).post(
        f"/api/v1/organizations/{organization_id}/missions/{mission_id}/resume"
    )
    assert resumed.status_code == 200, resumed.text
    body = resumed.json()

    assert str(body["mission"]["id"]) == mission_id
    assert body["mission"]["status"] == "completed"
    approved_task = next(task for task in body["tasks"] if str(task["id"]) == str(approval["task_id"]))
    assert approved_task["status"] == "completed"
    assert approved_task["output"]["execution"]["executed"] is False
    assert body["pending_approvals"] == []
    assert api.db.execute(
        "select count(*) as total from public.missions where id=%s and organization_id=%s",
        (mission_id, organization_id),
    ).fetchone()["total"] == 1
