"""Hub de connecteurs multi-tenant et coffre OAuth chiffre.

Les agents ne lisent jamais directement les jetons. Ils demandent une connexion
au hub, qui verifie l'organisation, le proprietaire et les scopes avant execution.
"""
import base64
import hashlib
import os
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import psycopg
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from psycopg import Connection

from app.access import get_active_membership, require_capability
from app.audit import record_event
from app.auth import AuthUser
from app.config import get_settings
from app.permissions import Capability, Role

CONNECTORS: tuple[dict[str, Any], ...] = (
    {"provider": "google_drive", "name": "Google Drive", "category": "knowledge", "description": "Rechercher et lire les fichiers autorises.", "scopes": ["drive.readonly"], "actions": ["search", "read"]},
    {"provider": "gmail", "name": "Gmail", "category": "communication", "description": "Rechercher les e-mails et preparer des brouillons.", "scopes": ["gmail.readonly", "gmail.compose"], "actions": ["search", "read", "draft"]},
    {"provider": "google_calendar", "name": "Google Calendar", "category": "planning", "description": "Consulter les disponibilites et preparer des evenements.", "scopes": ["calendar.events.readonly"], "actions": ["search", "read", "draft"]},
    {"provider": "microsoft_365", "name": "Microsoft 365", "category": "productivity", "description": "Outlook, OneDrive et calendrier Microsoft.", "scopes": ["openid", "offline_access", "User.Read"], "actions": ["search", "read", "draft"]},
    {"provider": "slack", "name": "Slack", "category": "communication", "description": "Rechercher les conversations et preparer des messages.", "scopes": ["channels:read", "search:read"], "actions": ["search", "read", "draft"]},
    {"provider": "notion", "name": "Notion", "category": "knowledge", "description": "Rechercher et lire les pages accessibles.", "scopes": ["read_content"], "actions": ["search", "read"]},
    {"provider": "hubspot", "name": "HubSpot", "category": "crm", "description": "Consulter les contacts, entreprises et opportunites.", "scopes": ["crm.objects.contacts.read", "crm.objects.companies.read"], "actions": ["search", "read"]},
    {"provider": "github", "name": "GitHub", "category": "development", "description": "Consulter les depots, issues et pull requests autorises.", "scopes": ["repo:status", "read:user"], "actions": ["search", "read"]},
)
PROVIDER_KEYS = frozenset(item["provider"] for item in CONNECTORS)


def list_catalog() -> list[dict[str, Any]]:
    return [dict(item) for item in CONNECTORS]


def list_connections(conn: Connection, actor: AuthUser, organization_id: UUID) -> list[dict]:
    membership = get_active_membership(conn, actor.id, organization_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    return conn.execute(
        """
        select id, provider, scope, owner_user_id, status, account_label,
               granted_scopes, connected_by, created_at, updated_at, revoked_at
        from public.connector_connections
        where organization_id = %s
          and (scope = 'organization' or owner_user_id = %s)
        order by created_at desc
        """,
        (organization_id, actor.id),
    ).fetchall()


def revoke_connection(conn: Connection, actor: AuthUser, organization_id: UUID, connection_id: UUID) -> None:
    membership = get_active_membership(conn, actor.id, organization_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    row = conn.execute(
        """
        select id, provider, scope, owner_user_id
        from public.connector_connections
        where id = %s and organization_id = %s
        """,
        (connection_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Connexion introuvable")
    if row["scope"] == "organization":
        require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_MANAGE)
    elif row["owner_user_id"] != actor.id:
        raise HTTPException(status_code=404, detail="Connexion introuvable")
    conn.execute("delete from public.connector_credentials where connection_id = %s", (connection_id,))
    conn.execute(
        """
        update public.connector_connections
        set status = 'revoked', revoked_at = now()
        where id = %s
        """,
        (connection_id,),
    )
    record_event(conn, organization_id, actor.id, "connector.revoked", {
        "provider": row["provider"], "scope": row["scope"], "connection_id": str(connection_id)
    })
    conn.commit()


def _cipher() -> AESGCM:
    encoded = get_settings().connector_encryption_key
    if not encoded:
        raise RuntimeError("HARMONIA_CONNECTOR_ENCRYPTION_KEY is not configured")
    try:
        key = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    except Exception as exc:
        raise RuntimeError("Invalid connector encryption key encoding") from exc
    if len(key) != 32:
        raise RuntimeError("Connector encryption key must decode to exactly 32 bytes")
    return AESGCM(key)


def encrypt_token(token: str, *, associated_data: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + _cipher().encrypt(nonce, token.encode("utf-8"), associated_data)


def decrypt_token(ciphertext: bytes, *, associated_data: bytes) -> str:
    nonce, payload = ciphertext[:12], ciphertext[12:]
    return _cipher().decrypt(nonce, payload, associated_data).decode("utf-8")


def store_oauth_tokens(
    conn: Connection,
    connection_id: UUID,
    access_token: str,
    refresh_token: str | None,
    expires_at: datetime | None,
    token_type: str | None = None,
) -> None:
    """A appeler uniquement apres callback OAuth valide cote serveur."""
    aad = str(connection_id).encode("ascii")
    access = encrypt_token(access_token, associated_data=aad)
    refresh = encrypt_token(refresh_token, associated_data=aad) if refresh_token else None
    conn.execute(
        """
        insert into public.connector_credentials
          (connection_id, access_token_ciphertext, refresh_token_ciphertext, token_type, expires_at)
        values (%s, %s, %s, %s, %s)
        on conflict (connection_id) do update set
          access_token_ciphertext = excluded.access_token_ciphertext,
          refresh_token_ciphertext = coalesce(excluded.refresh_token_ciphertext, connector_credentials.refresh_token_ciphertext),
          token_type = excluded.token_type,
          expires_at = excluded.expires_at,
          updated_at = now()
        """,
        (connection_id, access, refresh, token_type, expires_at),
    )
    conn.execute(
        "update public.connector_connections set status = 'connected' where id = %s",
        (connection_id,),
    )


def get_access_token(conn: Connection, actor: AuthUser, organization_id: UUID, provider: str) -> tuple[str, dict]:
    """Point d'entree unique des agents pour obtenir un jeton autorise."""
    membership = get_active_membership(conn, actor.id, organization_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    rows = conn.execute(
        """
        select c.id, c.scope, c.owner_user_id, c.granted_scopes,
               v.access_token_ciphertext, v.expires_at
        from public.connector_connections c
        join public.connector_credentials v on v.connection_id = c.id
        where c.organization_id = %s and c.provider = %s and c.status = 'connected'
          and (c.scope = 'organization' or c.owner_user_id = %s)
        order by case when c.scope = 'personal' then 0 else 1 end
        limit 1
        """,
        (organization_id, provider, actor.id),
    ).fetchone()
    if rows is None:
        raise HTTPException(status_code=404, detail="Aucune connexion autorisee pour ce connecteur")
    if rows["expires_at"] and rows["expires_at"] <= datetime.now(timezone.utc):
        raise HTTPException(status_code=409, detail="Le jeton du connecteur a expire")
    token = decrypt_token(bytes(rows["access_token_ciphertext"]), associated_data=str(rows["id"]).encode("ascii"))
    return token, {"connection_id": str(rows["id"]), "scope": rows["scope"], "granted_scopes": rows["granted_scopes"]}


def hash_oauth_state(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()
