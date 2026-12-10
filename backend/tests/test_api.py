"""Tests de bout en bout de l'API : authentification, rôles, mission ATLAS, approbation, audit, isolement.

Passent par le vrai chemin HTTP, avec de vrais jetons HS256 et la vraie base de test.
Le LLM est remplacé par FakeLLM ; aucun appel réseau vers OpenAI.
"""

def _create_org(api, people, name="Acme"):
    owner_id, owner_email = people["owner"]
    response = api.as_user(owner_id, owner_email).post("/api/v1/organizations", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _add(api, people, org_id, key, role):
    owner_id, owner_email = people["owner"]
    _, email = people[key]
    response = api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_id}/members", json={"email": email, "role": role}
    )
    assert response.status_code == 201, response.text
    return response


def _conversation(api, people, org_id, key="member"):
    user_id, email = people[key]
    response = api.as_user(user_id, email).post(
        f"/api/v1/organizations/{org_id}/conversations", json={"title": "Test"}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _org_setup(api, people):
    org_id = _create_org(api, people)
    _add(api, people, org_id, "member", "member")
    _add(api, people, org_id, "approver", "approver")
    return org_id, _conversation(api, people, org_id)


# ----- authentification -----

def test_requests_without_token_are_rejected(api):
    response = api.client.get("/api/v1/organizations")
    assert response.status_code == 401


def test_invalid_token_is_rejected(api):
    response = api.client.get("/api/v1/organizations", headers={"Authorization": "Bearer n-importe-quoi"})
    assert response.status_code == 401


def test_me_returns_authenticated_user(api, people):
    user_id, email = people["owner"]
    response = api.as_user(user_id, email).get("/api/v1/me")
    assert response.status_code == 200
    assert response.json() == {"id": str(user_id), "email": email}


# ----- organisations et rôles -----

def test_creator_becomes_owner_and_sees_the_organization(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    orgs = api.as_user(owner_id, owner_email).get("/api/v1/organizations").json()
    assert [(o["id"], o["role"]) for o in orgs] == [(org_id, "owner")]


def test_non_member_gets_404_not_403(api, people):
    org_id = _create_org(api, people)
    outsider_id, outsider_email = people["outsider"]
    response = api.as_user(outsider_id, outsider_email).get(f"/api/v1/organizations/{org_id}/conversations")
    assert response.status_code == 404


def test_admin_cannot_grant_owner_role(api, people):
    org_id = _create_org(api, people)
    _add(api, people, org_id, "member", "admin")
    admin_id, admin_email = people["member"]
    response = api.as_user(admin_id, admin_email).post(
        f"/api/v1/organizations/{org_id}/members",
        json={"email": people["approver"][1], "role": "owner"},
    )
    assert response.status_code == 403


def test_last_owner_cannot_demote_themselves(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    response = api.as_user(owner_id, owner_email).patch(
        f"/api/v1/organizations/{org_id}/members/{owner_id}", json={"role": "member"}
    )
    assert response.status_code == 409


def test_member_cannot_manage_members(api, people):
    org_id = _create_org(api, people)
    _add(api, people, org_id, "member", "member")
    member_id, member_email = people["member"]
    response = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/members", json={"email": people["approver"][1], "role": "member"}
    )
    assert response.status_code == 403


# ----- mission ATLAS avec approbation humaine -----

def test_sensitive_request_pauses_mission_until_human_approval(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]

    response = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Recherche les concurrents puis envoie un email à nos prospects"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["mission"]["status"] == "waiting_approval"
    statuses = {t["agent_key"]: t["status"] for t in body["tasks"]}
    assert statuses["research"] == "completed"
    assert statuses["business"] == "waiting_approval"
    assert statuses["auditor"] == "queued"
    assert len(body["pending_approvals"]) == 1
    assert "validation" in body["message"]


def test_requester_cannot_approve_their_own_request(api, people):
    org_id, conv_id = _org_setup(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    member = api.as_user(member_id, member_email)
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Envoie un email de prospection"},
    )
    approval_id = member.get(f"/api/v1/organizations/{org_id}/approvals").json()[0]["id"]
    decide_url = f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision"

    # Un simple membre ne peut pas décider.
    assert member.post(decide_url, json={"decision": "approve"}).status_code == 403

    # Promu approbateur, il reste bloqué : il ne valide pas sa propre demande.
    promoted = api.as_user(owner_id, owner_email).patch(
        f"/api/v1/organizations/{org_id}/members/{member_id}", json={"role": "approver"}
    )
    assert promoted.status_code == 200, promoted.text
    assert member.post(decide_url, json={"decision": "approve"}).status_code == 403

    # Un autre approbateur peut décider.
    other = api.as_user(approver_id, approver_email).post(decide_url, json={"decision": "approve"})
    assert other.status_code == 200, other.text


def test_approval_resumes_mission_and_never_claims_execution(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Recherche des leads et envoie un email de prospection"},
    )
    approval_id = api.as_user(approver_id, approver_email).get(
        f"/api/v1/organizations/{org_id}/approvals"
    ).json()[0]["id"]

    decided = api.as_user(approver_id, approver_email).post(
        f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision",
        json={"decision": "approve", "note": "OK pour le brouillon"},
    )
    assert decided.status_code == 200, decided.text
    body = decided.json()
    assert body["mission"]["status"] == "completed"
    business = next(t for t in body["tasks"] if t["agent_key"] == "business")
    assert business["status"] == "completed"
    assert business["output"]["execution"]["executed"] is False
    assert body["pending_approvals"] == []
    # La tâche "research", déjà terminée avant la pause, n'est pas rejouée à la reprise :
    # un seul appel par agent malgré le cycle pause -> décision -> reprise.
    calls = api.llm_holder["llm"].calls
    assert calls.count("research") == 1
    assert calls.count("business") == 1
    assert calls.count("auditor") == 1


def test_approval_decision_is_persisted_in_conversation_history(api, people):
    """Non-régression : la reprise de mission doit réapparaître dans /messages,
    pas seulement dans la réponse HTTP de la décision (sinon le message d'ATLAS
    disparaît dès qu'on recharge la conversation)."""
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Recherche des leads et envoie un email de prospection"},
    )
    approval_id = api.as_user(approver_id, approver_email).get(
        f"/api/v1/organizations/{org_id}/approvals"
    ).json()[0]["id"]
    decided = api.as_user(approver_id, approver_email).post(
        f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision",
        json={"decision": "approve"},
    )
    assert decided.status_code == 200, decided.text

    messages = api.as_user(member_id, member_email).get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    ).json()
    assert [m["role"] for m in messages] == ["user", "assistant", "assistant"]
    assert messages[-1]["agent_key"] == "atlas"
    assert messages[-1]["content"] == decided.json()["message"]


def test_second_decision_on_same_approval_is_refused(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Envoie un message à nos clients"},
    )
    approval_id = api.as_user(approver_id, approver_email).get(f"/api/v1/organizations/{org_id}/approvals").json()[0]["id"]
    url = f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision"
    assert api.as_user(approver_id, approver_email).post(url, json={"decision": "reject"}).status_code == 200
    assert api.as_user(approver_id, approver_email).post(url, json={"decision": "approve"}).status_code == 409


def test_rejected_action_is_cancelled_and_mission_completes_other_work(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Recherche la concurrence puis envoie un email"},
    )
    approval_id = api.as_user(approver_id, approver_email).get(f"/api/v1/organizations/{org_id}/approvals").json()[0]["id"]
    decided = api.as_user(approver_id, approver_email).post(
        f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision", json={"decision": "reject"}
    )
    body = decided.json()
    business = next(t for t in body["tasks"] if t["agent_key"] == "business")
    assert business["status"] == "cancelled"
    assert body["mission"]["status"] == "completed"


def test_without_llm_mission_fails_honestly(api, people):
    api.llm_holder["llm"] = None
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    body = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Analyse nos ventes"},
    ).json()
    assert body["mission"]["status"] == "failed"
    assert "OPENAI_API_KEY" in body["message"]
    assert all(t["status"] == "failed" for t in body["tasks"] if t["agent_key"] != "auditor")


def test_one_agent_failure_does_not_abort_the_other_tasks(api, people):
    """Une panne (réseau, réponse invalide...) sur UN agent ne doit ni interrompre les
    autres tâches de la mission, ni faire perdre leurs résultats déjà obtenus : la
    mission se termine en "failed" (au moins une tâche a échoué), mais chaque tâche
    reflète fidèlement son propre sort."""
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    api.llm_holder["llm"].fail_on = {"analyst"}
    body = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Recherche la concurrence et analyse nos chiffres"},
    ).json()
    assert body["mission"]["status"] == "failed"
    research = next(t for t in body["tasks"] if t["agent_key"] == "research")
    analyst = next(t for t in body["tasks"] if t["agent_key"] == "analyst")
    auditor = next(t for t in body["tasks"] if t["agent_key"] == "auditor")
    assert research["status"] == "completed"
    assert analyst["status"] == "failed"
    assert analyst["output"]["error"] == "erreur_agent"
    # L'auditeur tourne quand même et reçoit le résultat de "research" (déjà terminé).
    assert auditor["status"] == "completed"
    assert api.llm_holder["llm"].calls.count("research") == 1
    assert api.llm_holder["llm"].calls.count("analyst") == 1


def test_malformed_agent_output_is_rejected_and_other_agents_continue(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    api.llm_holder["llm"].invalid_on = {"analyst"}

    body = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Recherche la concurrence et analyse nos chiffres"},
    ).json()

    assert body["mission"]["status"] == "failed"
    tasks = {task["agent_key"]: task for task in body["tasks"]}
    assert tasks["research"]["status"] == "completed"
    assert tasks["analyst"]["status"] == "failed"
    assert tasks["analyst"]["output"]["error"] == "erreur_agent"
    assert tasks["auditor"]["status"] == "completed"
    assert api.llm_holder["llm"].calls.count("research") == 1
    assert api.llm_holder["llm"].calls.count("analyst") == 1
    assert api.llm_holder["llm"].calls.count("auditor") == 1


def test_conversation_history_is_persisted_in_order(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Analyse les ventes"},
    )
    messages = api.as_user(member_id, member_email).get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    ).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["agent_key"] == "atlas"


# ----- isolement multi-tenant -----

def test_other_tenant_cannot_touch_this_organization(api, people):
    org_id, conv_id = _org_setup(api, people)
    outsider_id, outsider_email = people["outsider"]
    client = api.as_user(outsider_id, outsider_email)
    assert client.get(f"/api/v1/organizations/{org_id}/conversations").status_code == 404
    assert client.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages").status_code == 404
    assert client.get(f"/api/v1/organizations/{org_id}/missions").status_code == 404
    assert client.get(f"/api/v1/organizations/{org_id}/approvals").status_code == 404
    assert client.get(f"/api/v1/organizations/{org_id}/audit-logs").status_code == 404
    assert client.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages", json={"content": "Bonjour"}
    ).status_code == 404


def test_mission_of_another_organization_is_invisible(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    mission_id = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Analyse les ventes"},
    ).json()["mission"]["id"]

    other_org = _create_org(api, people, name="Autre")
    outsider_id, outsider_email = people["outsider"]
    response = api.as_user(outsider_id, outsider_email).get(f"/api/v1/organizations/{other_org}/missions/{mission_id}")
    assert response.status_code == 404


# ----- audit -----

def test_audit_logs_are_restricted_to_owner_and_admin(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Analyse les ventes"},
    )
    assert api.as_user(member_id, member_email).get(f"/api/v1/organizations/{org_id}/audit-logs").status_code == 403
    owner_id, owner_email = people["owner"]
    logs = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/audit-logs").json()
    event_types = {log["event_type"] for log in logs}
    assert {"organization.created", "mission.created", "message.received", "mission.status_changed"} <= event_types
    # Le journal ne contient jamais le texte des messages.
    assert all("Analyse" not in str(log["payload"]) for log in logs)


def test_approval_decision_is_audited(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    approver_id, approver_email = people["approver"]
    api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Envoie un email de prospection"},
    )
    approval_id = api.as_user(approver_id, approver_email).get(f"/api/v1/organizations/{org_id}/approvals").json()[0]["id"]
    api.as_user(approver_id, approver_email).post(
        f"/api/v1/organizations/{org_id}/approvals/{approval_id}/decision", json={"decision": "approve"}
    )
    owner_id, owner_email = people["owner"]
    logs = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/audit-logs").json()
    assert "approval.requested" in {log["event_type"] for log in logs}
    assert "approval.decided" in {log["event_type"] for log in logs}


def test_terminal_mission_can_be_archived_without_deleting_conversation(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    member = api.as_user(member_id, member_email)

    created = member.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Analyse les ventes du trimestre"},
    )
    assert created.status_code == 201, created.text
    mission_id = created.json()["mission"]["id"]
    assert created.json()["mission"]["status"] == "completed"

    archived = member.post(f"/api/v1/organizations/{org_id}/missions/{mission_id}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["archived"] is True
    assert member.get(f"/api/v1/organizations/{org_id}/missions").json() == []
    assert member.get(f"/api/v1/organizations/{org_id}/missions/{mission_id}").status_code == 200
    assert member.get(f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages").status_code == 200


# ----- gestion des conversations et retours utilisateur -----

def test_member_can_archive_restore_and_delete_own_conversation(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    member = api.as_user(member_id, member_email)
    archived = member.post(f"/api/v1/organizations/{org_id}/conversations/{conv_id}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["archived"] is True
    assert member.get(f"/api/v1/organizations/{org_id}/conversations").json() == []
    restored = member.post(f"/api/v1/organizations/{org_id}/conversations/{conv_id}/restore")
    assert restored.status_code == 200, restored.text
    assert len(member.get(f"/api/v1/organizations/{org_id}/conversations").json()) == 1
    deleted = member.client.delete(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}",
        headers=member.headers,
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True


def test_user_can_rate_atlas_answer_and_change_rating(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    member = api.as_user(member_id, member_email)
    created = member.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Fais une analyse de données"},
    )
    assert created.status_code == 201, created.text
    messages = member.get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    ).json()
    answer = next(message for message in messages if message["role"] == "assistant")
    url = f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages/{answer['id']}/feedback"
    positive = member.client.put(url, json={"rating": 1}, headers=member.headers)
    assert positive.status_code == 200, positive.text
    assert positive.json()["rating"] == 1
    negative = member.client.put(url, json={"rating": -1}, headers=member.headers)
    assert negative.status_code == 200, negative.text
    assert negative.json()["rating"] == -1
    count = api.db.execute("select count(*) as total from public.message_feedback").fetchone()["total"]
    assert count == 1


def test_user_cannot_rate_their_own_message(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    member = api.as_user(member_id, member_email)
    created = member.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Bonjour"},
    )
    assert created.status_code == 201, created.text
    user_message = member.get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    ).json()[0]
    response = member.client.put(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages/{user_message['id']}/feedback",
        json={"rating": 1},
        headers=member.headers,
    )
    assert response.status_code == 422

def test_member_can_delete_own_message_and_history_refreshes(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    member = api.as_user(member_id, member_email)
    created = member.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Message à supprimer"},
    )
    assert created.status_code == 201, created.text
    messages_url = f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    user_message = next(m for m in member.get(messages_url).json() if m["role"] == "user")
    delete_url = f"{messages_url}/{user_message['id']}"
    deleted = member.client.delete(delete_url, headers=member.headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    assert all(m["id"] != user_message["id"] for m in member.get(messages_url).json())
    assert member.client.delete(delete_url, headers=member.headers).status_code == 404


def test_member_cannot_delete_message_from_another_members_conversation(api, people):
    org_id = _create_org(api, people)
    _add(api, people, org_id, "member", "member")
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]
    owner = api.as_user(owner_id, owner_email)
    member = api.as_user(member_id, member_email)
    conv_id = _conversation(api, people, org_id, key="owner")
    created = owner.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Message du propriétaire"},
    )
    assert created.status_code == 201, created.text
    messages_url = f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    user_message = next(m for m in owner.get(messages_url).json() if m["role"] == "user")
    response = member.client.delete(
        f"{messages_url}/{user_message['id']}", headers=member.headers
    )
    assert response.status_code == 403
    assert any(m["id"] == user_message["id"] for m in owner.get(messages_url).json())


def test_outsider_cannot_delete_conversation_or_message(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    member = api.as_user(member_id, member_email)
    created = member.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Message privé"},
    )
    assert created.status_code == 201, created.text
    messages = member.get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    ).json()
    user_message = next(m for m in messages if m["role"] == "user")
    outsider_id, outsider_email = people["outsider"]
    outsider = api.as_user(outsider_id, outsider_email)
    assert outsider.client.delete(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}",
        headers=outsider.headers,
    ).status_code == 404
    assert outsider.client.delete(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages/{user_message['id']}",
        headers=outsider.headers,
    ).status_code == 404


def test_conversation_with_pending_approval_cannot_be_deleted(api, people):
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    member = api.as_user(member_id, member_email)
    created = member.post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Envoie un email de prospection"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["mission"]["status"] == "waiting_approval"
    response = member.client.delete(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}",
        headers=member.headers,
    )
    assert response.status_code == 409
    assert member.get(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages"
    ).status_code == 200


def test_workspace_github_commit_requires_human_approval_capability(api, people, monkeypatch):
    from app import routes

    org_id = _create_org(api, people, name="Workspace")
    _add(api, people, org_id, "member", "member")
    monkeypatch.setattr(
        routes.connector_service,
        "write_github_repository_file",
        lambda *args: {"commit_sha": "confirmed-test-commit"},
    )
    url = f"/api/v1/organizations/{org_id}/workspace/github/repositories/owner/repo/file"
    payload = {
        "confirm": True,
        "path": "README.md",
        "expected_sha": "expected-sha",
        "content": "Nouvelle version",
        "commit_message": "Mise à jour du README",
    }

    member_id, member_email = people["member"]
    denied = api.as_user(member_id, member_email).put(url, json=payload)
    assert denied.status_code == 403

    owner_id, owner_email = people["owner"]
    allowed = api.as_user(owner_id, owner_email).put(url, json=payload)
    assert allowed.status_code == 200
    assert allowed.json()["commit_sha"] == "confirmed-test-commit"


def test_workspace_github_write_requires_explicit_confirmation(api, people):
    org_id = _create_org(api, people, name="Workspace confirmation")
    owner_id, owner_email = people["owner"]
    response = api.as_user(owner_id, owner_email).put(
        f"/api/v1/organizations/{org_id}/workspace/github/repositories/owner/repo/file",
        json={
            "confirm": False,
            "path": "README.md",
            "expected_sha": "expected-sha",
            "content": "Nouvelle version",
            "commit_message": "Mise à jour du README",
        },
    )
    assert response.status_code == 422


def test_simple_greeting_uses_atlas_conversation_only(api, people, monkeypatch):
    monkeypatch.setenv("ATLAS_CONVERSATION_MODE_ENABLED", "true")
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    response = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Dis-moi juste bonjour"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["mission"] is None
    assert body["tasks"] == []
    assert body["planner_mode"] == "conversation"
    assert body["message"] == "Bonjour !"
    assert api.llm_holder["llm"].calls == ["conversation"]
    assert api.db.execute("select count(*) as total from public.missions").fetchone()["total"] == 0


def test_explanatory_question_stays_in_atlas_conversation(api, people, monkeypatch):
    monkeypatch.setenv("ATLAS_CONVERSATION_MODE_ENABLED", "true")
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    response = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Peux-tu m'expliquer la différence entre un site web et une application ?"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["mission"] is None
    assert api.llm_holder["llm"].calls == ["conversation"]
    assert api.db.execute("select count(*) as total from public.missions").fetchone()["total"] == 0


def test_commercial_document_analysis_creates_analyst_mission(api, people, monkeypatch):
    monkeypatch.setenv("ATLAS_CONVERSATION_MODE_ENABLED", "true")
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    response = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Analyse ce document commercial"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["mission"] is not None
    assert "analyst" in [task["agent_key"] for task in body["tasks"]]
    assert api.llm_holder["llm"].calls.count("analyst") == 1
    assert "conversation" not in api.llm_holder["llm"].calls


def test_how_to_question_is_not_automatically_a_mission(api, people, monkeypatch):
    monkeypatch.setenv("ATLAS_CONVERSATION_MODE_ENABLED", "true")
    org_id, conv_id = _org_setup(api, people)
    member_id, member_email = people["member"]
    response = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/conversations/{conv_id}/messages",
        json={"content": "Comment créer un site web ?"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["mission"] is None
    assert api.llm_holder["llm"].calls == ["conversation"]
