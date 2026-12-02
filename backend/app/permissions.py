"""Règles d'autorisation pures, sans accès à la base.

Ces règles sont appliquées par le serveur à chaque requête et à chaque tâche.
Elles complètent les politiques RLS PostgreSQL, qui protègent les accès directs.
"""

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


ROLE_CAPABILITIES: dict[Role, frozenset[Capability]] = {
    Role.OWNER: frozenset(Capability),
    Role.ADMIN: frozenset({
        Capability.ORG_UPDATE,
        Capability.MEMBERS_READ,
        Capability.MEMBERS_MANAGE,
        Capability.MISSION_CREATE,
        Capability.MISSION_READ,
        Capability.APPROVAL_DECIDE,
        Capability.AUDIT_READ,
        Capability.INTEGRATIONS_READ,
        Capability.INTEGRATIONS_MANAGE,
    }),
    Role.APPROVER: frozenset({
        Capability.MEMBERS_READ,
        Capability.MISSION_CREATE,
        Capability.MISSION_READ,
        Capability.APPROVAL_DECIDE,
    }),
    Role.MEMBER: frozenset({
        Capability.MEMBERS_READ,
        Capability.MISSION_CREATE,
        Capability.MISSION_READ,
    }),
}


def has_capability(role: Role, capability: Capability) -> bool:
    return capability in ROLE_CAPABILITIES.get(role, frozenset())


def can_manage_member(actor: Role, target: Role) -> bool:
    """Un administrateur ne peut pas modifier un propriétaire."""
    if not has_capability(actor, Capability.MEMBERS_MANAGE):
        return False
    if actor is Role.OWNER:
        return True
    return target is not Role.OWNER


def can_assign_role(actor: Role, new_role: Role) -> bool:
    """Seul un propriétaire peut attribuer le rôle propriétaire."""
    if not has_capability(actor, Capability.MEMBERS_MANAGE):
        return False
    if actor is Role.OWNER:
        return True
    return new_role is not Role.OWNER


# Agents que chaque rôle peut mobiliser directement. L'auditeur est interne :
# ATLAS le lance toujours, en dernier, sur les résultats des autres agents.
AGENT_PERMISSIONS: dict[str, frozenset[Role]] = {
    "research": frozenset(Role),
    "business": frozenset(Role),
    "analyst": frozenset(Role),
    "support": frozenset(Role),
}
INTERNAL_AGENTS = frozenset({"auditor"})


def can_use_agent(role: Role, agent_key: str) -> bool:
    if agent_key in INTERNAL_AGENTS:
        return True
    allowed = AGENT_PERMISSIONS.get(agent_key)
    return allowed is not None and role in allowed


# Actions qui ne modifient rien à l'extérieur. Tout le reste exige une approbation.
NON_SENSITIVE_ACTIONS = frozenset({"read", "draft"})


def requires_approval(action: str) -> bool:
    """Échec fermé : une action inconnue est traitée comme sensible."""
    return action not in NON_SENSITIVE_ACTIONS
