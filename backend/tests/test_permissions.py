"""Matrice des rôles et règles d'approbation : tests purs, sans base de données."""

import pytest

from app.permissions import (
    Capability,
    Role,
    can_assign_role,
    can_manage_member,
    can_use_agent,
    has_capability,
    requires_approval,
)


@pytest.mark.parametrize(
    "role, capability, expected",
    [
        (Role.OWNER, Capability.AUDIT_READ, True),
        (Role.ADMIN, Capability.AUDIT_READ, True),
        (Role.APPROVER, Capability.AUDIT_READ, False),
        (Role.MEMBER, Capability.AUDIT_READ, False),
        (Role.MEMBER, Capability.MISSION_CREATE, True),
        (Role.MEMBER, Capability.APPROVAL_DECIDE, False),
        (Role.APPROVER, Capability.APPROVAL_DECIDE, True),
        (Role.APPROVER, Capability.MEMBERS_MANAGE, False),
        (Role.ADMIN, Capability.MEMBERS_MANAGE, True),
    ],
)
def test_capability_matrix(role, capability, expected):
    assert has_capability(role, capability) is expected


def test_admin_cannot_manage_owner_but_owner_can():
    assert can_manage_member(Role.ADMIN, Role.MEMBER) is True
    assert can_manage_member(Role.ADMIN, Role.OWNER) is False
    assert can_manage_member(Role.OWNER, Role.OWNER) is True


def test_only_owner_can_grant_owner_role():
    assert can_assign_role(Role.OWNER, Role.OWNER) is True
    assert can_assign_role(Role.ADMIN, Role.OWNER) is False
    assert can_assign_role(Role.ADMIN, Role.APPROVER) is True
    assert can_assign_role(Role.MEMBER, Role.MEMBER) is False


def test_internal_auditor_is_always_usable_and_unknown_agents_are_not():
    assert can_use_agent(Role.MEMBER, "auditor") is True
    assert can_use_agent(Role.MEMBER, "research") is True
    assert can_use_agent(Role.MEMBER, "agent-inconnu") is False


@pytest.mark.parametrize("action", ["read", "draft"])
def test_read_and_draft_actions_do_not_need_approval(action):
    assert requires_approval(action) is False


@pytest.mark.parametrize("action", ["send_outreach", "publish", "delete_data", "payment", "external_write", "action-inconnue", ""])
def test_unknown_or_external_actions_fail_closed(action):
    assert requires_approval(action) is True


def test_recruiter_is_available_to_all_authorized_member_roles():
    for role in Role:
        assert can_use_agent(role, "recruiter") is True
