"""Tests pour : PATCH /organizations/{id} (renommage), les connecteurs (intégrations)
et les invitations par e-mail (membres sans compte existant).
"""

from unittest.mock import patch
from uuid import UUID

from tests.test_api import _add, _create_org


# ----- renommage d'organisation -----

def test_owner_can_rename_organization(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    response = api.as_user(owner_id, owner_email).patch(
        f"/api/v1/organizations/{org_id}", json={"name": "Nouveau nom"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Nouveau nom"


def test_member_cannot_rename_organization(api, people):
    org_id = _create_org(api, people)
    member_id, member_email = people["member"]
    _add(api, people, org_id, "member", "member")
    response = api.as_user(member_id, member_email).patch(
        f"/api/v1/organizations/{org_id}", json={"name": "Piraté"}
    )
    assert response.status_code == 403, response.text


def test_outsider_cannot_rename_foreign_organization(api, people):
    org_id = _create_org(api, people)
    outsider_id, outsider_email = people["outsider"]
    response = api.as_user(outsider_id, outsider_email).patch(
        f"/api/v1/organizations/{org_id}", json={"name": "Piraté"}
    )
    assert response.status_code == 404, response.text


# ----- intégrations -----

def test_admin_can_create_and_list_integrations(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    created = api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_id}/integrations",
        json={"provider": "gmail", "secret_reference": "vault:gmail_prod"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["provider"] == "gmail"
    assert body["status"] == "not_configured"
    assert body["secret_reference"] == "vault:gmail_prod"

    listed = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/integrations")
    assert listed.status_code == 200
    assert [i["provider"] for i in listed.json()] == ["gmail"]


def test_duplicate_provider_is_refused(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_id}/integrations", json={"provider": "gmail"}
    )
    duplicate = api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_id}/integrations", json={"provider": "gmail"}
    )
    assert duplicate.status_code == 409, duplicate.text


def test_member_cannot_manage_integrations(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]
    _add(api, people, org_id, "member", "member")

    forbidden_create = api.as_user(member_id, member_email).post(
        f"/api/v1/organizations/{org_id}/integrations", json={"provider": "gmail"}
    )
    assert forbidden_create.status_code == 403

    # Un membre ne peut même pas lire les intégrations (réservé owner/admin).
    forbidden_read = api.as_user(member_id, member_email).get(
        f"/api/v1/organizations/{org_id}/integrations"
    )
    assert forbidden_read.status_code == 403


def test_update_integration_status_and_clear_secret_reference(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    created = api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_id}/integrations",
        json={"provider": "gmail", "secret_reference": "vault:gmail_prod"},
    ).json()

    updated = api.as_user(owner_id, owner_email).patch(
        f"/api/v1/organizations/{org_id}/integrations/{created['id']}",
        json={"status": "connected"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["status"] == "connected"
    assert body["secret_reference"] == "vault:gmail_prod"  # inchangé

    cleared = api.as_user(owner_id, owner_email).patch(
        f"/api/v1/organizations/{org_id}/integrations/{created['id']}",
        json={"secret_reference": ""},
    )
    assert cleared.json()["secret_reference"] is None


def test_delete_integration(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    created = api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_id}/integrations", json={"provider": "gmail"}
    ).json()
    response = api.client.delete(
        f"/api/v1/organizations/{org_id}/integrations/{created['id']}",
        headers=api.as_user(owner_id, owner_email).headers,
    )
    assert response.status_code == 204, response.text
    listed = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/integrations")
    assert listed.json() == []


def test_outsider_cannot_see_integrations_of_foreign_organization(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_id}/integrations", json={"provider": "gmail"}
    )
    outsider_id, outsider_email = people["outsider"]
    response = api.as_user(outsider_id, outsider_email).get(
        f"/api/v1/organizations/{org_id}/integrations"
    )
    assert response.status_code == 404  # pas membre : organisation "introuvable"


def test_integrations_are_isolated_between_organizations_at_the_rls_level(api, people, migrated_db_url):
    """Vérifie l'isolation au niveau PostgreSQL (RLS), pas seulement au niveau de l'API."""
    import psycopg

    org_a = _create_org(api, people, name="Org A")
    owner_id, owner_email = people["owner"]
    api.as_user(owner_id, owner_email).post(
        f"/api/v1/organizations/{org_a}/integrations", json={"provider": "gmail"}
    )

    conn = psycopg.connect(migrated_db_url, autocommit=True)
    try:
        conn.execute("set role authenticated")
        conn.execute(
            "select set_config('request.jwt.claim.sub', %s, false)",
            (str(people["outsider"][0]),),
        )
        rows = conn.execute("select provider from public.integrations where organization_id = %s", (org_a,)).fetchall()
        assert rows == []
    finally:
        conn.execute("reset role")
        conn.close()


# ----- invitations par e-mail -----

def test_add_member_with_existing_account_is_unchanged(api, people):
    """Non-régression : ajouter un membre qui a déjà un compte ne doit jamais appeler Supabase."""
    org_id = _create_org(api, people)
    with patch("app.supabase_admin.invite_user_by_email") as mocked_invite:
        response = _add(api, people, org_id, "member", "member")
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "active"
    mocked_invite.assert_not_called()


def test_add_member_without_account_invites_by_email(api, people):
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    new_user_id = UUID("11111111-1111-1111-1111-111111111111")

    def fake_invite(email: str) -> UUID:
        # Simule l'effet de bord réel d'un appel Supabase réussi : la ligne auth.users
        # existe déjà quand la fonction revient (c'est Supabase qui l'a créée).
        api.db.execute(
            "insert into auth.users (id, email) values (%s, %s)", (new_user_id, email)
        )
        return new_user_id

    with patch("app.supabase_admin.invite_user_by_email", side_effect=fake_invite) as mocked_invite:
        response = api.as_user(owner_id, owner_email).post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": "nouvelle.personne@exemple.test", "role": "member"},
        )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "invited"
    assert body["user_id"] == str(new_user_id)
    mocked_invite.assert_called_once_with("nouvelle.personne@exemple.test")

    members = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/members").json()
    invited = next(m for m in members if m["user_id"] == str(new_user_id))
    assert invited["status"] == "invited"
    assert invited["email"] == "nouvelle.personne@exemple.test"


def test_invitation_without_service_role_key_fails_honestly(api, people):
    """Sans SUPABASE_SERVICE_ROLE_KEY configurée, l'invitation échoue proprement (503),
    elle ne prétend jamais avoir réussi."""
    from app.config import get_settings

    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    get_settings.cache_clear()
    try:
        response = api.as_user(owner_id, owner_email).post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": "personne@exemple.test", "role": "member"},
        )
    finally:
        get_settings.cache_clear()
    assert response.status_code == 503, response.text


def test_invited_member_is_promoted_to_active_on_first_authenticated_request(api, people):
    """Dès que la personne invitée s'authentifie (JWT valide = compte confirmé côté
    Supabase), son statut passe de "invited" à "active" sans action manuelle."""
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    invited_id = UUID("22222222-2222-2222-2222-222222222222")
    invited_email = "future.membre@exemple.test"

    def fake_invite(email: str) -> UUID:
        api.db.execute("insert into auth.users (id, email) values (%s, %s)", (invited_id, email))
        return invited_id

    with patch("app.supabase_admin.invite_user_by_email", side_effect=fake_invite):
        api.as_user(owner_id, owner_email).post(
            f"/api/v1/organizations/{org_id}/members",
            json={"email": invited_email, "role": "member"},
        )

    before = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/members").json()
    assert next(m for m in before if m["user_id"] == str(invited_id))["status"] == "invited"

    # Première requête authentifiée de la personne invitée elle-même.
    me = api.as_user(invited_id, invited_email).get(f"/api/v1/organizations/{org_id}/missions")
    assert me.status_code == 200, me.text

    after = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/members").json()
    assert next(m for m in after if m["user_id"] == str(invited_id))["status"] == "active"


def test_suspended_member_still_cannot_access_despite_invited_promotion_logic(api, people):
    """Garde-fou : la promotion "invited -> active" ne doit jamais s'appliquer à un
    membre suspendu."""
    org_id = _create_org(api, people)
    owner_id, owner_email = people["owner"]
    member_id, member_email = people["member"]
    _add(api, people, org_id, "member", "member")
    members = api.as_user(owner_id, owner_email).get(f"/api/v1/organizations/{org_id}/members").json()
    target = next(m for m in members if m["email"] == member_email)
    api.as_user(owner_id, owner_email).patch(
        f"/api/v1/organizations/{org_id}/members/{target['user_id']}", json={"status": "suspended"}
    )
    response = api.as_user(member_id, member_email).get(f"/api/v1/organizations/{org_id}/missions")
    assert response.status_code == 404
