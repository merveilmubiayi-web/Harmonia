"""Fabriques de données pour les tests d'intégration (exécutées en superutilisateur, sans RLS)."""

import uuid


def create_user(db, email: str) -> uuid.UUID:
    user_id = uuid.uuid4()
    db.execute("insert into auth.users (id, email) values (%s, %s)", (user_id, email))
    return user_id


def add_membership(db, org_id, user_id, role: str) -> None:
    db.execute(
        "insert into public.memberships (organization_id, user_id, role) values (%s, %s, %s)",
        (org_id, user_id, role),
    )


def create_org_with_owner(db, owner_id, name: str = "Org") -> uuid.UUID:
    org_id = db.execute(
        "insert into public.organizations (name, created_by) values (%s, %s) returning id",
        (name, owner_id),
    ).fetchone()["id"]
    add_membership(db, org_id, owner_id, "owner")
    return org_id


def create_conversation(db, org_id, user_id) -> uuid.UUID:
    return db.execute(
        "insert into public.conversations (organization_id, created_by) values (%s, %s) returning id",
        (org_id, user_id),
    ).fetchone()["id"]


def create_task(db, org_id, user_id) -> uuid.UUID:
    mission_id = db.execute(
        """insert into public.missions (organization_id, created_by, title, objective)
           values (%s, %s, 'M', 'O') returning id""",
        (org_id, user_id),
    ).fetchone()["id"]
    return db.execute(
        """insert into public.tasks (organization_id, mission_id, agent_key, title)
           values (%s, %s, 'research', 'T') returning id""",
        (org_id, mission_id),
    ).fetchone()["id"]
