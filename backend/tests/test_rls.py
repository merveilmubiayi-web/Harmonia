"""Isolation multi-tenant côté PostgreSQL : RLS, droits et contraintes d'organisation.

Ces tests exigent TEST_DATABASE_URL (voir README).
"""

import json

import psycopg
import pytest

from tests.db_helpers import add_membership, create_conversation, create_org_with_owner, create_task, create_user


def act_as(db, user_id) -> None:
    db.execute("set role authenticated")
    db.execute("select set_config('request.jwt.claim.sub', %s, false)", (str(user_id),))


def act_as_anon(db) -> None:
    db.execute("set role anon")


def reset_role(db) -> None:
    db.execute("reset role")
    db.execute("select set_config('request.jwt.claim.sub', '', false)")


def expect_denied(db, sql, params, error_type) -> None:
    with pytest.raises(error_type):
        with db.transaction():
            db.execute(sql, params)


def test_anon_role_has_no_access_to_business_tables(db):
    owner = create_user(db, "anon-owner@example.test")
    create_org_with_owner(db, owner)
    act_as_anon(db)
    expect_denied(db, "select id from public.organizations", None, psycopg.errors.InsufficientPrivilege)
    expect_denied(db, "select visitor_hash from public.public_guest_usage", None, psycopg.errors.InsufficientPrivilege)
    reset_role(db)


def test_user_only_sees_their_own_organizations(db):
    alice = create_user(db, "alice-rls@example.test")
    bob = create_user(db, "bob-rls@example.test")
    org_a = create_org_with_owner(db, alice, "A")
    create_org_with_owner(db, bob, "B")
    act_as(db, alice)
    visible = [row["id"] for row in db.execute("select id from public.organizations").fetchall()]
    reset_role(db)
    assert visible == [org_a]


def test_user_cannot_read_messages_of_another_organization(db):
    alice = create_user(db, "alice-msg@example.test")
    bob = create_user(db, "bob-msg@example.test")
    create_org_with_owner(db, alice, "A")
    org_b = create_org_with_owner(db, bob, "B")
    conv_b = create_conversation(db, org_b, bob)
    db.execute(
        "insert into public.messages (organization_id, conversation_id, role, content) values (%s, %s, 'user', 'secret')",
        (org_b, conv_b),
    )
    act_as(db, alice)
    visible = db.execute("select id from public.messages").fetchall()
    reset_role(db)
    assert visible == []


def test_user_cannot_create_organization_directly(db):
    alice = create_user(db, "alice-org@example.test")
    act_as(db, alice)
    expect_denied(
        db,
        "insert into public.organizations (name, created_by) values ('Pirate', %s)",
        (alice,),
        psycopg.errors.InsufficientPrivilege,
    )
    reset_role(db)


def test_user_cannot_modify_memberships_directly(db):
    alice = create_user(db, "alice-mem@example.test")
    org = create_org_with_owner(db, alice)
    act_as(db, alice)
    expect_denied(
        db,
        "update public.memberships set role = 'member' where organization_id = %s",
        (org,),
        psycopg.errors.InsufficientPrivilege,
    )
    reset_role(db)


def test_user_cannot_create_missions_or_tasks_directly(db):
    alice = create_user(db, "alice-mis@example.test")
    org = create_org_with_owner(db, alice)
    act_as(db, alice)
    expect_denied(
        db,
        "insert into public.missions (organization_id, created_by, title, objective) values (%s, %s, 'x', 'y')",
        (org, alice),
        psycopg.errors.InsufficientPrivilege,
    )
    expect_denied(
        db,
        "insert into public.tasks (organization_id, mission_id, agent_key, title) values (%s, gen_random_uuid(), 'research', 'x')",
        (org,),
        psycopg.errors.InsufficientPrivilege,
    )
    reset_role(db)


def test_user_cannot_create_conversation_in_foreign_organization(db):
    alice = create_user(db, "alice-conv@example.test")
    bob = create_user(db, "bob-conv@example.test")
    create_org_with_owner(db, alice, "A")
    org_b = create_org_with_owner(db, bob, "B")
    act_as(db, alice)
    expect_denied(
        db,
        "insert into public.conversations (organization_id, created_by) values (%s, %s)",
        (org_b, alice),
        psycopg.errors.InsufficientPrivilege,
    )
    reset_role(db)


def test_audit_logs_are_visible_to_admins_only(db):
    owner = create_user(db, "owner-audit@example.test")
    member = create_user(db, "member-audit@example.test")
    org = create_org_with_owner(db, owner)
    add_membership(db, org, member, "member")
    db.execute(
        "insert into public.audit_logs (organization_id, actor_id, event_type) values (%s, %s, 'test.event')",
        (org, owner),
    )
    act_as(db, member)
    member_view = db.execute("select id from public.audit_logs").fetchall()
    reset_role(db)
    act_as(db, owner)
    owner_view = db.execute("select id from public.audit_logs").fetchall()
    reset_role(db)
    assert member_view == []
    assert len(owner_view) == 1


def test_message_cannot_point_to_conversation_of_another_organization(db):
    alice = create_user(db, "alice-fk@example.test")
    bob = create_user(db, "bob-fk@example.test")
    org_a = create_org_with_owner(db, alice, "A")
    org_b = create_org_with_owner(db, bob, "B")
    conv_a = create_conversation(db, org_a, alice)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with db.transaction():
            db.execute(
                "insert into public.messages (organization_id, conversation_id, role, content) values (%s, %s, 'user', 'x')",
                (org_b, conv_a),
            )


def test_last_active_owner_cannot_be_demoted(db):
    alice = create_user(db, "alice-owner@example.test")
    org = create_org_with_owner(db, alice)
    with pytest.raises(psycopg.errors.CheckViolation):
        with db.transaction():
            db.execute(
                "update public.memberships set role = 'member' where organization_id = %s and user_id = %s",
                (org, alice),
            )


def test_only_one_pending_approval_per_task(db):
    alice = create_user(db, "alice-appr@example.test")
    org = create_org_with_owner(db, alice)
    task = create_task(db, org, alice)
    db.execute(
        "insert into public.approvals (organization_id, task_id, requested_by, action_summary) values (%s, %s, %s, 'a')",
        (org, task, alice),
    )
    with pytest.raises(psycopg.errors.UniqueViolation):
        with db.transaction():
            db.execute(
                "insert into public.approvals (organization_id, task_id, requested_by, action_summary) values (%s, %s, %s, 'b')",
                (org, task, alice),
            )


def test_anonymous_supabase_auth_session_cannot_access_any_org_data(db):
    """Anonymous Auth JWTs also carry role=authenticated: RLS must still deny them."""
    owner = create_user(db, "anonymous-session-owner@example.test")
    org = create_org_with_owner(db, owner)
    db.execute(
        "insert into public.profiles (id) values (%s) on conflict (id) do nothing",
        (owner,),
    )
    db.execute("set role authenticated")
    db.execute(
        "select set_config('request.jwt.claims', %s, false)",
        (json.dumps({
            "sub": str(owner),
            "role": "authenticated",
            "is_anonymous": True,
        }),),
    )
    visible_orgs = db.execute("select id from public.organizations").fetchall()
    visible_profiles = db.execute("select id from public.profiles").fetchall()
    reset_role(db)
    assert visible_orgs == []
    assert visible_profiles == []


def test_security_definer_helpers_are_not_exposed_as_public_rpc(db):
    public_exec = db.execute(
        "select has_function_privilege('authenticated', 'public.is_active_org_member(uuid)', 'EXECUTE') as allowed"
    ).fetchone()["allowed"]
    public_role_exec = db.execute(
        "select has_function_privilege('authenticated', 'public.has_org_role(uuid, public.member_role[])', 'EXECUTE') as allowed"
    ).fetchone()["allowed"]
    private_exec = db.execute(
        "select has_function_privilege('authenticated', 'private.is_active_org_member(uuid)', 'EXECUTE') as allowed"
    ).fetchone()["allowed"]
    assert public_exec is False
    assert public_role_exec is False
    assert private_exec is True

    policy = db.execute(
        "select qual from pg_policies where schemaname = 'public' and tablename = 'organizations' and policyname = 'organization_select_member'"
    ).fetchone()
    assert policy is not None
    assert "private.is_active_org_member" in policy["qual"]
