"""Tests de concurrence réelle (v0.4, point 3 du cahier des charges).

Ces tests utilisent de vrais threads et, pour certains, une connexion PostgreSQL
indépendante de celle de l'API : ils ne sont possibles que parce que la fixture `api`
ouvre désormais une vraie connexion par requête (voir conftest.py), comme en
production, au lieu d'une connexion unique partagée par savepoints.
"""

import threading

import psycopg
import pytest

from tests.test_api import _org_setup

SENSITIVE_MESSAGE = "Recherche des leads et envoie un email de prospection"


def _start_mission_with_one_pending_approval(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": SENSITIVE_MESSAGE},
    )
    approval_id = api.as_user(approver_id, approver_email).get(
        f"/api/v1/organizations/{org_id}/approvals"
    ).json()[0]["id"]
    return org_id, approval_id


def test_decision_releases_the_lock_before_calling_the_llm(api, people, migrated_db_url):
    """Non-régression du point 3 : le verrou FOR UPDATE de l'approbation doit être
    relâché AVANT d'entrer dans resume_mission (qui peut appeler le LLM plusieurs
    fois), pas seulement à la fin de toute la requête HTTP.

    Avant le correctif, decide_approval gardait une seule transaction ouverte du
    verrouillage jusqu'à la fin de la requête : une connexion séparée tentant de
    verrouiller la même ligne pendant l'appel IA restait bloquée tout ce temps. On le
    vérifie ici avec un vrai appel IA ralenti (FakeLLM.pause_on) et une connexion de
    sonde utilisant FOR UPDATE NOWAIT, qui échoue immédiatement si un verrou est encore
    posé ailleurs.
    """
    org_id, approval_id = _start_mission_with_one_pending_approval(api, people)
    approver_id, approver_email = people["approver"]

    llm = api.llm_holder["llm"]
    llm.pause_on = "auditor"  # dernier appel IA du resume (business a déjà son brouillon)

    outcome = {}

    def decide():
        outcome["response"] = api.as_user(approver_id, approver_email).post(
            f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision",
            json={"decision": "approve"},
        )

    thread = threading.Thread(target=decide)
    thread.start()
    try:
        assert llm.entered.wait(timeout=5), "l'appel IA de l'auditeur n'a jamais démarré"

        probe = psycopg.connect(migrated_db_url, autocommit=True)
        try:
            with probe.transaction():
                probe.execute(
                    "select id from public.approvals where id = %s for update nowait",
                    (approval_id,),
                )
        except psycopg.errors.LockNotAvailable:
            pytest.fail(
                "Le verrou FOR UPDATE est encore posé pendant l'appel IA : "
                "decide_approval ne le relâche pas assez tôt."
            )
        finally:
            probe.close()
    finally:
        llm.release.set()
        thread.join(timeout=5)

    assert not thread.is_alive(), "la requête de décision ne s'est jamais terminée"
    assert outcome["response"].status_code == 200, outcome["response"].text
    assert outcome["response"].json()["mission"]["status"] == "completed"


def test_concurrent_decisions_on_the_same_approval_yield_exactly_one_winner(api, people):
    """Deux décisions concurrentes sur la même approbation : l'une doit réussir (200),
    l'autre doit être refusée (409) — jamais les deux, et la mission n'est traitée
    qu'une seule fois (l'auditeur n'est appelé qu'une fois)."""
    org_id, approval_id = _start_mission_with_one_pending_approval(api, people)
    approver_id, approver_email = people["approver"]

    results: list[int] = [0, 0]
    start = threading.Barrier(2, timeout=5)

    def decide(slot, decision):
        start.wait()
        response = api.as_user(approver_id, approver_email).post(
            f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision",
            json={"decision": decision},
        )
        results[slot] = response.status_code

    threads = [
        threading.Thread(target=decide, args=(0, "approve")),
        threading.Thread(target=decide, args=(1, "reject")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
        assert not t.is_alive()

    assert sorted(results) == [200, 409], results
    assert api.llm_holder["llm"].calls.count("auditor") == 1


def test_orphaned_running_task_is_retried_not_stuck(api, people, migrated_db_url):
    """Simule un processus interrompu juste après avoir marqué une tâche "running"
    (après le commit de ce statut, mais avant l'appel IA suivant) : la tâche reste
    donc "running" en base sans qu'aucun appel IA n'ait eu lieu pour elle. Vérifie
    qu'une reprise ultérieure la retente (au lieu de la laisser bloquée pour
    toujours), sans la rejouer deux fois une fois terminée.
    """
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": SENSITIVE_MESSAGE},
    )
    approval_id = api.as_user(approver_id, approver_email).get(
        f"/api/v1/organizations/{org_id}/approvals"
    ).json()[0]["id"]

    # Trouve la tâche "auditor" (dernière du plan, donc encore "queued" à ce stade) et la
    # fait passer à "running" directement en base, comme le ferait le code de production
    # juste avant d'appeler l'agent — simule l'interruption juste après ce commit.
    conn = psycopg.connect(migrated_db_url, autocommit=True)
    try:
        row = conn.execute(
            "select id from public.tasks where organization_id = %s and agent_key = 'auditor'",
            (org_id,),
        ).fetchone()
        assert row is not None, "tâche auditor introuvable"
        task_id = row[0]
        conn.execute("update public.tasks set status = 'running' where id = %s", (task_id,))
    finally:
        conn.close()

    decided = api.as_user(approver_id, approver_email).post(
        f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision",
        json={"decision": "approve"},
    )
    assert decided.status_code == 200, decided.text
    body = decided.json()
    assert body["mission"]["status"] == "completed"
    auditor = next(t for t in body["tasks"] if t["agent_key"] == "auditor")
    assert auditor["status"] == "completed"
    # Une seule exécution de l'auditeur malgré le "running" orphelin trouvé au départ.
    assert api.llm_holder["llm"].calls.count("auditor") == 1


def test_pause_and_explicit_resume_preserve_completed_tasks(api, people):
    """Interrompt une mission pendant un appel agent, puis la reprend sans rejouer
    les tâches déjà terminées ni créer une seconde mission."""
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    llm = api.llm_holder["llm"]
    llm.pause_on = "analyst"
    outcome = {}

    def start():
        outcome["response"] = api.as_user(member_id, member_email).post(
            f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
            json={"content": "Recherche la concurrence et analyse les données"},
        )

    thread = threading.Thread(target=start)
    thread.start()
    try:
        assert llm.entered.wait(timeout=5), "l'appel de l'analyste n'a jamais démarré"
        mission = api.db.execute(
            """
            select id from public.missions
            where organization_id = %s and conversation_id = %s
            order by created_at desc limit 1
            """,
            (org_id, conv_id),
        ).fetchone()
        assert mission is not None
        mission_id = str(mission["id"])
        stopped = api.as_user(member_id, member_email).post(
            f"/api/v1/organizations/{org_id}/missions/{mission_id}/cancel"
        )
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["status"] == "paused"
        # Tant que le graphe initial n'a pas relâché son verrou, une reprise concurrente
        # doit être refusée plutôt que de lancer un second graphe sur les mêmes tâches.
        premature = api.as_user(member_id, member_email).post(
            f"/api/v1/organizations/{org_id}/missions/{mission_id}/resume"
        )
        assert premature.status_code == 409, premature.text
    finally:
        llm.release.set()
        thread.join(timeout=10)

    assert not thread.is_alive(), "la mission initiale ne s'est pas arrêtée proprement"
    assert outcome["response"].status_code == 201, outcome["response"].text
    paused = outcome["response"].json()
    assert paused["mission"]["status"] == "paused"
    research = next(task for task in paused["tasks"] if task["agent_key"] == "research")
    analyst = next(task for task in paused["tasks"] if task["agent_key"] == "analyst")
    assert research["status"] == "completed"
    assert analyst["status"] == "queued"
    # Simule un redémarrage brutal après le commit de l'état running : la reprise doit
    # récupérer cette tâche orpheline dès qu'elle détient le verrou exclusif.
    api.db.execute(
        "update public.tasks set status = 'running' where id = %s",
        (analyst["id"],),
    )
    assert llm.calls.count("research") == 1
    assert llm.calls.count("analyst") == 1

    resumed = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/missions/{mission_id}/resume"
    )
    assert resumed.status_code == 200, resumed.text
    body = resumed.json()
    assert body["mission"]["status"] == "completed"
    assert next(task for task in body["tasks"] if task["agent_key"] == "research")["status"] == "completed"
    assert next(task for task in body["tasks"] if task["agent_key"] == "analyst")["status"] == "completed"
    assert llm.calls.count("research") == 1
    assert llm.calls.count("analyst") == 2
