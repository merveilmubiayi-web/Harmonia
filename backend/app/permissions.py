"""Règles d'autorisation pures, sans accès à la base."""

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    APPROVER = "approver"


class Capability(StrEnum):
    ORG_UPDATE = "org:update"
    MEMBERS_READ = "members:read"
    MEMBERS_MANAGE = "members:manage"
    MISSION_CREATE = "mission:create"
    MISSION_READ = "mission:read"
    APPROVAL_DECIDE = "approval:decide"
    AUDIT_READ = "audit:read"
    INTEGRATIONS_READ = "integrations:read"
    INTEGRATIONS_MANAGE = "integrations:manage"
    OPERATIONS_MANAGE = "operations:manage"
    AGENTS_MANAGE = "agents:manage"


ROLE_CAPABILITIES: dict[Role, frozenset[Capability]] = {
    Role.OWNER: frozenset(Capability),
    Role.ADMIN: frozenset({
        Capability.ORG_UPDATE, Capability.MEMBERS_READ, Capability.MEMBERS_MANAGE,
        Capability.MISSION_CREATE, Capability.MISSION_READ, Capability.APPROVAL_DECIDE,
        Capability.AUDIT_READ, Capability.INTEGRATIONS_READ, Capability.INTEGRATIONS_MANAGE,
        Capability.OPERATIONS_MANAGE, Capability.AGENTS_MANAGE,
    }),
    Role.APPROVER: frozenset({Capability.MEMBERS_READ, Capability.MISSION_CREATE, Capability.MISSION_READ, Capability.APPROVAL_DECIDE}),
    Role.MEMBER: frozenset({Capability.MEMBERS_READ, Capability.MISSION_CREATE, Capability.MISSION_READ}),
}


def has_capability(role: Role, capability: Capability) -> bool:
    return capability in ROLE_CAPABILITIES.get(role, frozenset())


def can_manage_member(actor: Role, target: Role) -> bool:
    if not has_capability(actor, Capability.MEMBERS_MANAGE):
        return False
    return actor is Role.OWNER or target is not Role.OWNER


def can_assign_role(actor: Role, new_role: Role) -> bool:
    if not has_capability(actor, Capability.MEMBERS_MANAGE):
        return False
    return actor is Role.OWNER or new_role is not Role.OWNER


# ATLAS garde le contrôle général interne ; les spécialistes restent accessibles selon les rôles.
AGENT_PERMISSIONS: dict[str, frozenset[Role]] = {
    "research": frozenset(Role), "deepseek_reasoner": frozenset(Role), "recruiter": frozenset(Role), "business": frozenset(Role), "analyst": frozenset(Role),
    "support": frozenset(Role), "writer": frozenset(Role), "coder": frozenset(Role), "claude_codeur": frozenset(Role), "code_auditor": frozenset(Role),
    "legal_advisor": frozenset(Role), "security_auditor": frozenset(Role),
}
INTERNAL_AGENTS = frozenset({"auditor"})


def can_use_agent(role: Role, agent_key: str) -> bool:
    if agent_key in INTERNAL_AGENTS:
        return True
    allowed = AGENT_PERMISSIONS.get(agent_key)
    return allowed is not None and role in allowed


NON_SENSITIVE_ACTIONS = frozenset({"read", "draft"})


def requires_approval(action: str) -> bool:
    return action not in NON_SENSITIVE_ACTIONS
