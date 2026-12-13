"""OAuth 2.0 Authorization Code + PKCE and provider API access for Harmonia."""
import base64
import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, urlencode, urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException
from psycopg import Connection

from app.access import get_active_membership, require_capability
from app.audit import record_event
from app.auth import AuthUser
from app.config import get_settings
from app.permissions import Capability

# Provider metadata is server-owned. Client secrets are read only from backend env.
OAUTH = {
    "google_drive": {
        "client": ("google_client_id", "google_client_secret"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": ["https://www.googleapis.com/auth/drive.readonly", "https://www.googleapis.com/auth/drive.file"],
        "pkce": True,
    },
    "gmail": {
        "client": ("google_client_id", "google_client_secret"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.compose"],
        "pkce": True,
    },
    "google_calendar": {
        "client": ("google_client_id", "google_client_secret"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": ["https://www.googleapis.com/auth/calendar.events"],
        "pkce": True,
    },
    "microsoft_365": {
        "client": ("microsoft_client_id", "microsoft_client_secret"),
        "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scopes": ["openid", "profile", "offline_access", "User.Read", "Mail.Read", "Files.Read.All", "Calendars.Read"],
        "pkce": True,
    },
    "slack": {
        "client": ("slack_client_id", "slack_client_secret"),
        "authorize": "https://slack.com/oauth/v2/authorize",
        "token": "https://slack.com/api/oauth.v2.access",
        # Slack OAuth v2 separates bot scopes (scope) from user scopes (user_scope).
        "scopes": ["channels:read"],
        "pkce": False,
    },
    "notion": {
        "client": ("notion_client_id", "notion_client_secret"),
        "authorize": "https://api.notion.com/v1/oauth/authorize",
        "token": "https://api.notion.com/v1/oauth/token",
        "scopes": ["read_content"],
        "pkce": False,
    },
    "hubspot": {
        "client": ("hubspot_client_id", "hubspot_client_secret"),
        "authorize": "https://app.hubspot.com/oauth/authorize",
        "token": "https://api.hubapi.com/oauth/v1/token",
        "scopes": ["crm.objects.contacts.read", "crm.objects.companies.read", "crm.objects.deals.read"],
        "pkce": False,
    },
    "github": {
        "client": ("github_client_id", "github_client_secret"),
        "authorize": "https://github.com/login/oauth/authorize",
        "token": "https://github.com/login/oauth/access_token",
        # repo grants repository content read/write; workflow is required for Actions workflow files.
        "scopes": ["read:user", "read:org", "repo", "workflow"],
        "pkce": False,
    },
    "linkedin": {
        "client": ("linkedin_client_id", "linkedin_client_secret"),
        "authorize": "https://www.linkedin.com/oauth/v2/authorization",
        "token": "https://www.linkedin.com/oauth/v2/accessToken",
        "scopes": ["openid", "profile", "email"],
        "pkce": False,
    },
}

# Connectors are exposed by least privilege to the specialist that needs them.
# Read access is scoped by agent; write operations use the separate allowlist below
# and are only executed after a persisted human approval.
AGENT_CONNECTOR_ACCESS: dict[str, frozenset[str]] = {
    "recruiter": frozenset({"google_drive", "gmail", "google_calendar"}),
    "research": frozenset({"google_drive", "gmail", "google_calendar", "microsoft_365", "slack", "notion", "hubspot", "github"}),
    "business": frozenset({"gmail", "google_drive", "google_calendar", "microsoft_365", "slack", "notion", "hubspot"}),
    "analyst": frozenset({"google_drive", "google_calendar", "microsoft_365", "notion"}),
    "support": frozenset({"gmail", "google_calendar", "microsoft_365", "slack", "hubspot", "google_drive"}),
    "writer": frozenset({"gmail", "google_drive", "notion"}),
    "coder": frozenset({"github", "google_drive"}),
    "code_auditor": frozenset({"github", "google_drive"}),
    "security_auditor": frozenset({"github", "google_drive"}),
    "auditor": frozenset({"google_drive", "gmail", "google_calendar", "microsoft_365", "slack", "notion", "hubspot", "github"}),
    "legal_advisor": frozenset({"google_drive", "notion"}),
}


def agent_can_access_connector(agent_key: str, provider: str) -> bool:
    """Return whether a specialist is allowed to receive read/search results from a provider."""
    return provider in AGENT_CONNECTOR_ACCESS.get(agent_key, frozenset())

# Écritures externes : liste plus restrictive que les droits de lecture.
AGENT_CONNECTOR_ACTIONS: dict[str, frozenset[str]] = {
    "business": frozenset({
        "gmail.create_draft", "gmail.send_email",
        "google_drive.create_file", "google_drive.update_file", "google_drive.delete_file",
        "google_calendar.create_event", "google_calendar.update_event", "google_calendar.delete_event",
    }),
    "support": frozenset({
        "gmail.create_draft", "gmail.send_email",
        "google_calendar.create_event", "google_calendar.update_event",
    }),
    "writer": frozenset({
        "gmail.create_draft", "gmail.send_email",
        "google_drive.create_file", "google_drive.update_file",
    }),
    "recruiter": frozenset({
        "gmail.create_draft", "gmail.send_email",
        "google_calendar.create_event", "google_calendar.update_event",
    }),
}


def agent_can_execute_connector_action(agent_key: str, provider: str, operation: str) -> bool:
    return f"{provider}.{operation}" in AGENT_CONNECTOR_ACTIONS.get(agent_key, frozenset())


CONNECTORS = (
    {"provider": "google_drive", "name": "Google Drive", "category": "knowledge", "actions": ["search", "read", "create_file", "update_file", "delete_file"]},
    {"provider": "gmail", "name": "Gmail", "category": "communication", "actions": ["search", "read", "create_draft", "send_email"]},
    {"provider": "google_calendar", "name": "Google Calendar", "category": "planning", "actions": ["search", "read", "create_event", "update_event", "delete_event"]},
    {"provider": "microsoft_365", "name": "Microsoft 365", "category": "productivity", "actions": ["search", "read"]},
    {"provider": "slack", "name": "Slack", "category": "communication", "actions": ["search", "read"]},
    {"provider": "notion", "name": "Notion", "category": "knowledge", "actions": ["search", "read"]},
    {"provider": "hubspot", "name": "HubSpot", "category": "crm", "actions": ["search", "read"]},
    {"provider": "github", "name": "GitHub", "category": "development", "actions": ["search", "read", "write"]},
    {"provider": "linkedin", "name": "LinkedIn", "category": "professional_network", "actions": ["profile"]},
    {"provider": "tavily", "name": "Tavily", "category": "research", "actions": ["search", "read"]},
    {"provider": "firecrawl", "name": "Firecrawl", "category": "research", "actions": ["search", "read"]},
    {"provider": "serper", "name": "Serper", "category": "research", "actions": ["search", "read"]},
    {"provider": "apollo", "name": "Apollo", "category": "sales", "actions": ["search", "read"]},
    {"provider": "linear", "name": "Linear", "category": "project_management", "actions": ["search", "read"]},
    {"provider": "stripe", "name": "Stripe", "category": "payments", "actions": ["search", "read"]},
    {"provider": "flutterwave", "name": "Flutterwave", "category": "payments", "actions": ["search", "read"]},
    {"provider": "paystack", "name": "Paystack", "category": "payments", "actions": ["search", "read"]},
    {"provider": "hunter", "name": "Hunter", "category": "sales", "actions": ["search", "read"]},
    {"provider": "resend", "name": "Resend", "category": "communication", "actions": ["search", "read"]},
    {"provider": "jira", "name": "Jira", "category": "project_management", "actions": ["search", "read"]},
    {"provider": "ayrshare", "name": "Ayrshare", "category": "social_media", "actions": ["profile"]},
)


def list_agent_access(conn: Connection, actor: AuthUser, organization_id: UUID) -> list[dict[str, Any]]:
    require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_READ)
    return [
        {
            "agent_key": agent_key,
            "read_providers": sorted(providers),
            "write_actions": [
                {
                    "provider": action.split(".", 1)[0],
                    "operation": action.split(".", 1)[1],
                    "approval_required": True,
                }
                for action in sorted(AGENT_CONNECTOR_ACTIONS.get(agent_key, frozenset()))
            ],
        }
        for agent_key, providers in sorted(AGENT_CONNECTOR_ACCESS.items())
    ]


def list_catalog() -> list[dict[str, Any]]:
    settings = get_settings()
    catalog = []
    for item in CONNECTORS:
        provider = item["provider"]
        setup_note = None
        if provider in API_KEY_MCP_PROVIDERS:
            scopes = ["api_key", "read"]
            configured = True
            auth_type = "api_key"
            setup_note = "Saisissez une clé API personnelle ou partagée avec l’organisation. Elle sera chiffrée côté serveur."
        else:
            client_attr, secret_attr = OAUTH[provider]["client"]
            configured = bool(getattr(settings, client_attr, None) and getattr(settings, secret_attr, None))
            scopes = OAUTH[provider]["scopes"]
            auth_type = "oauth"
        if provider == "linkedin":
            setup_note = f"Profil OpenID Connect uniquement. Callback : {_redirect_uri('linkedin')}. Configurez LINKEDIN_CLIENT_ID et LINKEDIN_CLIENT_SECRET dans Render ; les offres sont recherchées via le Web public."
        if provider == "jira":
            setup_note = "Site Atlassian Cloud HTTPS (*.atlassian.net), e-mail du compte et jeton API Jira. Lecture seule."
        if provider == "ayrshare":
            setup_note = "Clé API Ayrshare et Profile Key facultative. Consultation du profil et des réseaux liés uniquement ; aucune publication."
        if provider == "github":
            setup_note = (f"Accès aux dépôts GitHub. Lecture, modification et commit sur la branche par défaut après confirmation humaine dans l’atelier ; workflows et fichiers secrets exclus. Callback : {_redirect_uri('github')}. "
                          "Configurez GITHUB_CLIENT_ID et GITHUB_CLIENT_SECRET dans Render. "
                          "Autorisations demandées : read:user, read:org, repo et workflow. "
                          "Le scope repo donne un accès étendu aux dépôts privés et publics du compte ; "
                          "une GitHub App à permissions limitées par dépôt sera préférable avant ouverture à grande échelle.")
        catalog.append(dict(item, scopes=scopes, configured=configured, setup_note=setup_note, auth_type=auth_type))
    return catalog



API_KEY_MCP_PROVIDERS = frozenset({"tavily", "firecrawl", "serper", "apollo", "linear", "stripe", "flutterwave", "paystack", "hunter", "resend", "jira", "ayrshare"})


def connect_api_key(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    provider: str,
    api_key: str,
    scope: str = "organization",
    account_label: str | None = None,
) -> dict[str, Any]:
    """Store an organization/personal API key encrypted in the existing connector vault."""
    if provider not in API_KEY_MCP_PROVIDERS:
        raise HTTPException(status_code=422, detail="Ce fournisseur ne prend pas encore en charge la connexion par clé API.")
    if scope not in {"organization", "personal"}:
        raise HTTPException(status_code=422, detail="Portée invalide")
    secret = api_key.strip()
    if len(secret) < 8:
        raise HTTPException(status_code=422, detail="Clé API invalide")
    if provider == "jira":
        try:
            details = json.loads(secret)
        except (TypeError, json.JSONDecodeError):
            raise HTTPException(status_code=422, detail="Jira exige l’URL du site Atlassian, l’e-mail du compte et un jeton API.") from None
        if not isinstance(details, dict):
            raise HTTPException(status_code=422, detail="Configuration Jira invalide.")
        site_url = str(details.get("site_url") or "").strip().rstrip("/")
        email = str(details.get("email") or "").strip()
        api_token = str(details.get("api_token") or "").strip()
        parsed = urlsplit(site_url)
        hostname = (parsed.hostname or "").lower()
        if (
            parsed.scheme != "https"
            or not hostname.endswith(".atlassian.net")
            or parsed.netloc.lower() != hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"}
            or not email or "@" not in email or len(email) > 254
            or len(api_token) < 8
        ):
            raise HTTPException(status_code=422, detail="Configuration Jira invalide. Utilisez un site HTTPS *.atlassian.net, un e-mail et un jeton API.")
        secret = json.dumps({"site_url": site_url, "email": email, "api_token": api_token}, separators=(",", ":"))
        account_label = site_url
    elif provider == "ayrshare":
        try:
            details = json.loads(secret)
        except (TypeError, json.JSONDecodeError):
            raise HTTPException(status_code=422, detail="Ayrshare exige une clé API valide.") from None
        if not isinstance(details, dict):
            raise HTTPException(status_code=422, detail="Identifiants Ayrshare invalides.")
        primary_key = str(details.get("api_key") or "").strip()
        profile_key = str(details.get("profile_key") or "").strip()
        if len(primary_key) < 8 or len(profile_key) > 512:
            raise HTTPException(status_code=422, detail="Identifiants Ayrshare invalides.")
        secret = json.dumps({"api_key": primary_key, "profile_key": profile_key or None}, separators=(",", ":"))
    if get_active_membership(conn, actor.id, organization_id) is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    if scope == "organization":
        require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_MANAGE)

    owner_id = actor.id if scope == "personal" else None
    existing = conn.execute(
        """select id from public.connector_connections
           where organization_id=%s and provider=%s and scope=%s
             and coalesce(owner_user_id, '00000000-0000-0000-0000-000000000000'::uuid)
                 = coalesce(%s, '00000000-0000-0000-0000-000000000000'::uuid)
             and status <> 'revoked' limit 1""",
        (organization_id, provider, scope, owner_id),
    ).fetchone()
    if existing:
        connection_id = existing["id"]
        conn.execute(
            """update public.connector_connections
               set status='connected', connected_by=%s, account_label=%s,
                   granted_scopes=ARRAY['api_key','read']::text[], revoked_at=null, updated_at=now()
               where id=%s""",
            (actor.id, (account_label or "").strip()[:160] or None, connection_id),
        )
    else:
        row = conn.execute(
            """insert into public.connector_connections
               (organization_id,provider,scope,owner_user_id,connected_by,status,account_label,granted_scopes)
               values (%s,%s,%s,%s,%s,'connected',%s,ARRAY['api_key','read']::text[])
               returning id""",
            (organization_id, provider, scope, owner_id, actor.id, (account_label or "").strip()[:160] or None),
        ).fetchone()
        connection_id = row["id"]

    ciphertext = encrypt_token(secret, associated_data=str(connection_id).encode())
    conn.execute(
        """insert into public.connector_credentials
           (connection_id,access_token_ciphertext,refresh_token_ciphertext,encryption_key_version,token_type,expires_at,updated_at)
           values (%s,%s,null,1,'api_key',null,now())
           on conflict (connection_id) do update
           set access_token_ciphertext=excluded.access_token_ciphertext,
               refresh_token_ciphertext=null,encryption_key_version=1,
               token_type='api_key',expires_at=null,updated_at=now()""",
        (connection_id, ciphertext),
    )
    conn.commit()
    return {
        "id": str(connection_id),
        "provider": provider,
        "scope": scope,
        "status": "connected",
        "account_label": (account_label or "").strip()[:160] or None,
    }


def _cipher() -> Any:
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    encoded = get_settings().connector_encryption_key
    if not encoded:
        raise RuntimeError("HARMONIA_CONNECTOR_ENCRYPTION_KEY is not configured")
    key = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    if len(key) != 32:
        raise RuntimeError("Connector encryption key must decode to exactly 32 bytes")
    return AESGCM(key)


def encrypt_token(token: str, *, associated_data: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + _cipher().encrypt(nonce, token.encode(), associated_data)


def decrypt_token(ciphertext: bytes, *, associated_data: bytes) -> str:
    return _cipher().decrypt(ciphertext[:12], ciphertext[12:], associated_data).decode()


def _extract_granted_scopes(provider: str, payload: dict[str, Any]) -> list[str]:
    """Extract scopes actually reported by OAuth; never infer Google write grants."""
    granted: list[str] = []
    for raw_scopes in (
        payload.get("scope"),
        payload.get("scopes"),
        (payload.get("authed_user") or {}).get("scope"),
    ):
        if isinstance(raw_scopes, str):
            granted.extend(raw_scopes.replace(",", " ").split())
        elif isinstance(raw_scopes, list):
            granted.extend(raw_scopes)
    if not granted and provider not in {"google_drive", "gmail", "google_calendar"}:
        # Some read-only providers do not return scope metadata in token responses.
        # Google write actions require an explicit grant from the provider.
        granted = list(OAUTH[provider]["scopes"])
    return sorted(set(granted))


def hash_oauth_state(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def _redirect_uri(provider: str) -> str:
    base = get_settings().connector_oauth_redirect_base_url.rstrip("/")
    return f"{base}/api/v1/connectors/oauth/{provider}/callback"


def start_oauth(conn: Connection, actor: AuthUser, organization_id: UUID, provider: str, scope: str) -> dict:
    if provider not in OAUTH:
        raise HTTPException(status_code=404, detail="Connecteur inconnu")
    if scope not in {"organization", "personal"}:
        raise HTTPException(status_code=422, detail="Portée invalide")
    membership = get_active_membership(conn, actor.id, organization_id)
    if membership is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    if scope == "organization":
        require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_MANAGE)

    settings = get_settings()
    client_attr, secret_attr = OAUTH[provider]["client"]
    client_id, client_secret = getattr(settings, client_attr), getattr(settings, secret_attr)
    if not client_id or not client_secret:
        raise HTTPException(status_code=503, detail=f"Application OAuth {provider} non configurée côté serveur")

    owner_id = actor.id if scope == "personal" else None
    existing = conn.execute(
        """select id, status from public.connector_connections
           where organization_id=%s and provider=%s and scope=%s
             and coalesce(owner_user_id, '00000000-0000-0000-0000-000000000000'::uuid)
                 = coalesce(%s, '00000000-0000-0000-0000-000000000000'::uuid)
             and status <> 'revoked' limit 1""",
        (organization_id, provider, scope, owner_id),
    ).fetchone()
    if existing and existing["status"] == "connected":
        # Réautorisation des scopes : conserver la connexion et ses jetons actuels
        # jusqu'à la réussite du nouvel échange OAuth. Un échec ne coupe donc pas
        # une intégration déjà fonctionnelle.
        connection_id = existing["id"]
    elif existing:
        connection_id = existing["id"]
        conn.execute("delete from public.connector_credentials where connection_id=%s", (connection_id,))
        conn.execute("update public.connector_connections set status='pending', connected_by=%s, revoked_at=null where id=%s", (actor.id, connection_id))
    else:
        row = conn.execute(
            """insert into public.connector_connections
               (organization_id, provider, scope, owner_user_id, connected_by, status)
               values (%s,%s,%s,%s,%s,'pending') returning id""",
            (organization_id, provider, scope, owner_id, actor.id),
        ).fetchone()
        connection_id = row["id"]

    # Invalidate older pending attempts for this connection before issuing a new state.
    conn.execute("update public.connector_oauth_states set consumed_at=now() where connection_id=%s and consumed_at is null", (connection_id,))
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64) if OAUTH[provider]["pkce"] else None
    redirect_uri = _redirect_uri(provider)
    conn.execute(
        """insert into public.connector_oauth_states
           (state_hash, organization_id, user_id, provider, scope, connection_id,
            code_verifier_ciphertext, redirect_uri, expires_at)
           values (%s,%s,%s,%s,%s,%s,%s,%s,now()+interval '10 minutes')""",
        (
            hash_oauth_state(state), organization_id, actor.id, provider, scope, connection_id,
            encrypt_token(verifier, associated_data=str(connection_id).encode()) if verifier else None,
            redirect_uri,
        ),
    )
    conn.commit()

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(OAUTH[provider]["scopes"]),
        "state": state,
    }
    if provider == "google_drive" or provider == "gmail" or provider == "google_calendar":
        params.update({"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"})
    if provider == "microsoft_365":
        params["response_mode"] = "query"
    if provider == "slack":
        params["user_scope"] = "search:read,users:read"
    if provider == "notion":
        params["owner"] = "user"
    if verifier:
        params["code_challenge"] = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params["code_challenge_method"] = "S256"
    return {"authorization_url": OAUTH[provider]["authorize"] + "?" + urlencode(params), "provider": provider, "scope": scope}


async def finish_oauth(conn: Connection, provider: str, code: str, state: str) -> dict:
    if provider not in OAUTH:
        raise HTTPException(status_code=404, detail="Connecteur inconnu")
    row = conn.execute(
        """update public.connector_oauth_states
           set consumed_at=now()
           where state_hash=%s and provider=%s and consumed_at is null and expires_at > now()
           returning organization_id,user_id,scope,connection_id,code_verifier_ciphertext,redirect_uri""",
        (hash_oauth_state(state), provider),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=400, detail="État OAuth invalide, expiré ou déjà utilisé")
    connection_id = row["connection_id"]
    membership = get_active_membership(conn, row["user_id"], row["organization_id"])
    if membership is None:
        raise HTTPException(status_code=403, detail="L'accès à cette organisation a été révoqué")
    if row["scope"] == "organization":
        require_capability(conn, AuthUser(id=row["user_id"], email=None), row["organization_id"], Capability.INTEGRATIONS_MANAGE)
    pending = conn.execute(
        "select id from public.connector_connections where id=%s and status in ('pending','connected')",
        (connection_id,),
    ).fetchone()
    if pending is None:
        raise HTTPException(status_code=409, detail="Cette connexion a été annulée")
    verifier = decrypt_token(bytes(row["code_verifier_ciphertext"]), associated_data=str(connection_id).encode()) if row["code_verifier_ciphertext"] else None

    # Persist one-time state consumption before the outbound token exchange.
    # Otherwise two concurrent callbacks can both observe the uncommitted update
    # and race to redeem the same authorization code.
    conn.commit()

    settings = get_settings()
    client_attr, secret_attr = OAUTH[provider]["client"]
    client_id, client_secret = getattr(settings, client_attr), getattr(settings, secret_attr)
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": row["redirect_uri"],
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if verifier:
        form["code_verifier"] = verifier
    headers = {"Accept": "application/json"}
    auth = None
    if provider == "notion":
        auth = (client_id, client_secret)
        form.pop("client_id", None)
        form.pop("client_secret", None)
    async with httpx.AsyncClient(timeout=25) as client:
        if provider == "notion":
            headers["Content-Type"] = "application/json"
            response = await client.post(OAUTH[provider]["token"], json=form, headers=headers, auth=auth)
        else:
            response = await client.post(OAUTH[provider]["token"], data=form, headers=headers, auth=auth)
        response.raise_for_status()
        payload = response.json()
        if provider == "slack" and not payload.get("ok"):
            raise HTTPException(status_code=502, detail="Le fournisseur Slack a refusé l'autorisation")
    access = payload.get("access_token")
    if not access:
        raise HTTPException(status_code=502, detail="Le fournisseur n'a pas retourné de jeton d'accès")
    if provider == "slack" and isinstance(payload.get("authed_user"), dict):
        access = payload["authed_user"].get("access_token") or access
    expires = payload.get("expires_in")
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(expires)) if expires else None
    granted_scopes = _extract_granted_scopes(provider, payload)
    label = payload.get("workspace_name") or payload.get("team", {}).get("name") if isinstance(payload.get("team"), dict) else payload.get("workspace_name")
    # Retrieve a non-secret account label for providers exposing a profile endpoint.
    try:
        profile_url = {
            "google_drive": "https://www.googleapis.com/oauth2/v2/userinfo",
            "gmail": "https://www.googleapis.com/oauth2/v2/userinfo",
            "google_calendar": "https://www.googleapis.com/oauth2/v2/userinfo",
            "microsoft_365": "https://graph.microsoft.com/v1.0/me",
            "slack": "https://slack.com/api/auth.test",
            "github": "https://api.github.com/user",
            "linkedin": "https://api.linkedin.com/v2/userinfo",
        }.get(provider)
        if profile_url:
            async with httpx.AsyncClient(timeout=15) as client:
                profile = await client.get(profile_url, headers={"Authorization": f"Bearer {access}", "Accept": "application/json", "Notion-Version": "2022-06-28"})
                if profile.is_success:
                    data = profile.json()
                    label = data.get("email") or data.get("name") or data.get("login") or data.get("team") or data.get("user") or label
    except Exception:
        pass
    aad = str(connection_id).encode()
    access_cipher = encrypt_token(access, associated_data=aad)
    refresh_token = payload.get("refresh_token")
    refresh_cipher = encrypt_token(refresh_token, associated_data=aad) if refresh_token else None
    conn.execute(
        """insert into public.connector_credentials
           (connection_id,access_token_ciphertext,refresh_token_ciphertext,token_type,expires_at)
           values (%s,%s,%s,%s,%s)
           on conflict(connection_id) do update set
             access_token_ciphertext=excluded.access_token_ciphertext,
             refresh_token_ciphertext=coalesce(excluded.refresh_token_ciphertext,public.connector_credentials.refresh_token_ciphertext),
             token_type=excluded.token_type,expires_at=excluded.expires_at,updated_at=now()""",
        (connection_id, access_cipher, refresh_cipher, payload.get("token_type"), expires_at),
    )
    conn.execute(
        """update public.connector_connections
           set status='connected', account_label=%s, granted_scopes=%s, updated_at=now()
           where id=%s""",
        (str(label)[:250] if label else None, granted_scopes, connection_id),
    )
    record_event(conn, row["organization_id"], row["user_id"], "connector.connected", {
        "provider": provider, "scope": row["scope"], "connection_id": str(connection_id)
    })
    conn.commit()
    return {"connected": True, "provider": provider, "scope": row["scope"], "account_label": label}


def list_connections(conn: Connection, actor: AuthUser, organization_id: UUID) -> list[dict]:
    if get_active_membership(conn, actor.id, organization_id) is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    return conn.execute(
        """select id,provider,scope,owner_user_id,status,account_label,granted_scopes,
                  connected_by,created_at,updated_at,revoked_at
           from public.connector_connections
           where organization_id=%s and (scope='organization' or owner_user_id=%s)
           order by created_at desc""",
        (organization_id, actor.id),
    ).fetchall()


def revoke_connection(conn: Connection, actor: AuthUser, organization_id: UUID, connection_id: UUID) -> None:
    if get_active_membership(conn, actor.id, organization_id) is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    row = conn.execute(
        "select id,provider,scope,owner_user_id from public.connector_connections where id=%s and organization_id=%s",
        (connection_id, organization_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Connexion introuvable")
    if row["scope"] == "organization":
        require_capability(conn, actor, organization_id, Capability.INTEGRATIONS_MANAGE)
    elif row["owner_user_id"] != actor.id:
        raise HTTPException(status_code=404, detail="Connexion introuvable")
    conn.execute("delete from public.connector_credentials where connection_id=%s", (connection_id,))
    conn.execute("update public.connector_connections set status='revoked',revoked_at=now() where id=%s", (connection_id,))
    record_event(conn, organization_id, actor.id, "connector.revoked", {
        "provider": row["provider"], "scope": row["scope"], "connection_id": str(connection_id)
    })
    conn.commit()


def _github_workspace_token(
    conn: Connection, actor: AuthUser, organization_id: UUID, *, require_workflow_scope: bool = False
) -> str:
    """Récupère le jeton GitHub d'une connexion autorisée sans jamais l'exposer au client."""
    if get_active_membership(conn, actor.id, organization_id) is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable")
    row = conn.execute(
        """select c.id, c.granted_scopes, cr.access_token_ciphertext
           from public.connector_connections c
           join public.connector_credentials cr on cr.connection_id=c.id
           where c.organization_id=%s and c.provider='github' and c.status='connected'
             and (c.scope='organization' or c.owner_user_id=%s)
           order by case when c.scope='personal' then 0 else 1 end
           limit 1""",
        (organization_id, actor.id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail="Connectez d'abord GitHub dans les connecteurs de Harmonia.")
    if "repo" not in (row["granted_scopes"] or []):
        raise HTTPException(status_code=403, detail="La connexion GitHub ne possède pas l'autorisation de lecture des dépôts.")
    if require_workflow_scope and "workflow" not in (row["granted_scopes"] or []):
        raise HTTPException(
            status_code=403,
            detail="Reconnectez GitHub dans Harmonia pour autoriser le lancement contrôlé des workflows GitHub Actions.",
        )
    try:
        return decrypt_token(bytes(row["access_token_ciphertext"]), associated_data=str(row["id"]).encode())
    except Exception:
        raise HTTPException(status_code=503, detail="Impossible de déchiffrer la connexion GitHub. Vérifiez la clé de chiffrement.") from None


def _workspace_path_is_protected(path: str) -> bool:
    parts = [part.lower() for part in path.split("/") if part]
    name = parts[-1] if parts else ""
    return (
        (parts and parts[0] == ".github" and len(parts) > 1 and parts[1] == "workflows")
        or any(part in {"secrets", "private", ".ssh", ".aws"} for part in parts)
        or name == ".env" or name.startswith(".env.")
        or name.endswith((".pem", ".key", ".p12", ".pfx", ".secret", ".token"))
        or name in {
            "credentials.json", "service-account.json", "id_rsa", "id_ed25519",
            ".netrc", ".npmrc", ".pypirc"
        }
    )


def _validate_workspace_path(path: str) -> None:
    if not path or len(path) > 1000 or path.startswith("/") or any(part in {"", ".", ".."} for part in path.split("/")):
        raise HTTPException(status_code=422, detail="Chemin de fichier invalide.")
    if _workspace_path_is_protected(path):
        raise HTTPException(status_code=403, detail="Ce fichier est protégé et ne peut pas être ouvert dans l'atelier.")


def _github_forbidden_detail(response: httpx.Response, *, action: str) -> tuple[int, str]:
    """Convertit les signaux GitHub 401/403 en diagnostic utile, sans exposer le jeton."""
    if response.status_code == 401:
        return 401, "La connexion GitHub a expiré ou le jeton a été révoqué. Reconnectez GitHub dans les connecteurs Harmonia."
    if response.headers.get("X-RateLimit-Remaining") == "0":
        return 429, "La limite de requêtes GitHub est atteinte. Réessayez après le renouvellement du quota."
    if response.headers.get("X-GitHub-SSO"):
        return 403, "L'organisation GitHub exige une autorisation SSO pour cette connexion. Autorisez l'application Harmonia dans les paramètres SSO de l'organisation, puis reconnectez GitHub."
    try:
        provider_message = str((response.json() or {}).get("message") or "").lower()
    except (ValueError, AttributeError, TypeError):
        provider_message = ""
    if "resource not accessible by integration" in provider_message:
        return 403, "L'application GitHub connectée ne possède pas les permissions nécessaires pour cette ressource. Vérifiez ses permissions de dépôt et réautorisez l'accès."
    granted = response.headers.get("X-OAuth-Scopes", "").strip()
    required = response.headers.get("X-Accepted-OAuth-Scopes", "").strip()
    scope_info = []
    if granted:
        scope_info.append(f"autorisations accordées : {granted}")
    if required:
        scope_info.append(f"autorisations attendues par GitHub : {required}")
    suffix = (" " + "; ".join(scope_info) + ".") if scope_info else ""
    return 403, f"GitHub a refusé {action} (HTTP 403). Vérifiez les droits du compte sur le dépôt et reconnectez GitHub dans Harmonia.{suffix}"


def _github_api_get(token: str, path: str, params: dict | None = None) -> Any:
    """Appel GitHub borné, vers l'API officielle uniquement."""
    try:
        with httpx.Client(timeout=18, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }) as client:
            response = client.get(f"https://api.github.com{path}", params=params)
        if response.status_code == 404:
            raise HTTPException(status_code=404, detail="Dépôt ou fichier introuvable, ou accès GitHub insuffisant.")
        if response.status_code in {401, 403}:
            status, detail = _github_forbidden_detail(response, action="la lecture")
            raise HTTPException(status_code=status, detail=detail)
        response.raise_for_status()
        return response.json()
    except HTTPException:
        raise
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="GitHub est momentanément inaccessible. Réessayez plus tard.") from None


def _github_api_put(token: str, path: str, payload: dict) -> Any:
    """Écriture via l'API GitHub officielle, uniquement après confirmation explicite côté API."""
    try:
        with httpx.Client(timeout=25, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }) as client:
            response = client.put(f"https://api.github.com{path}", json=payload)
        if response.status_code in {409, 422}:
            raise HTTPException(status_code=409, detail="GitHub a détecté un conflit ou refusé le commit. Rechargez le fichier et vérifiez les protections de branche.")
        if response.status_code in {401, 403}:
            raise HTTPException(status_code=403, detail="GitHub a refusé l'écriture. Vérifiez les permissions du connecteur et les règles de la branche.")
        response.raise_for_status()
        return response.json()
    except HTTPException:
        raise
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="GitHub est momentanément inaccessible. Aucun résultat d'écriture n'a été confirmé.") from None


def _validate_github_repo(owner: str, repo: str) -> None:
    import re
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", owner):
        raise HTTPException(status_code=422, detail="Propriétaire GitHub invalide.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repo) or repo in {".", ".."}:
        raise HTTPException(status_code=422, detail="Nom de dépôt GitHub invalide.")


def list_github_repositories(conn: Connection, actor: AuthUser, organization_id: UUID) -> list[dict]:
    token = _github_workspace_token(conn, actor, organization_id)
    data = _github_api_get(token, "/user/repos", {
        "sort": "updated", "direction": "desc", "per_page": 30,
        "affiliation": "owner,collaborator,organization_member",
    })
    if not isinstance(data, list):
        raise HTTPException(status_code=502, detail="GitHub a retourné une liste de dépôts invalide.")
    return [{
        "id": item.get("id"),
        "full_name": item.get("full_name"),
        "name": item.get("name"),
        "owner": item.get("owner", {}).get("login"),
        "private": bool(item.get("private")),
        "default_branch": item.get("default_branch") or "main",
        "description": (item.get("description") or "")[:500],
        "html_url": item.get("html_url"),
        "updated_at": item.get("updated_at"),
    } for item in data[:30] if isinstance(item, dict)]


def list_github_repository_files(
    conn: Connection, actor: AuthUser, organization_id: UUID, owner: str, repo: str, path: str = "", ref: str | None = None
) -> list[dict]:
    _validate_github_repo(owner, repo)
    if path:
        _validate_workspace_path(path)
    token = _github_workspace_token(conn, actor, organization_id)
    params = {"ref": ref[:120]} if ref else None
    encoded_path = quote(path, safe="/") if path else ""
    data = _github_api_get(token, f"/repos/{owner}/{repo}/contents/{encoded_path}", params)
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise HTTPException(status_code=502, detail="GitHub a retourné un contenu inattendu.")
    return [{
        "name": item.get("name"),
        "path": item.get("path"),
        "type": item.get("type"),
        "size": item.get("size", 0),
        "sha": item.get("sha"),
        "html_url": item.get("html_url"),
    } for item in data[:100] if isinstance(item, dict) and item.get("type") in {"file", "dir"}
        and not _workspace_path_is_protected(str(item.get("path") or ""))]


def read_github_repository_file(
    conn: Connection, actor: AuthUser, organization_id: UUID, owner: str, repo: str, path: str, ref: str | None = None
) -> dict:
    _validate_github_repo(owner, repo)
    _validate_workspace_path(path)
    token = _github_workspace_token(conn, actor, organization_id)
    params = {"ref": ref[:120]} if ref else None
    encoded_path = quote(path, safe="/")
    data = _github_api_get(token, f"/repos/{owner}/{repo}/contents/{encoded_path}", params)
    if not isinstance(data, dict) or data.get("type") != "file":
        raise HTTPException(status_code=422, detail="Ce chemin ne désigne pas un fichier.")
    if int(data.get("size") or 0) > 1_000_000:
        raise HTTPException(status_code=413, detail="Fichier trop volumineux pour l'atelier (maximum 1 Mo).")
    if data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
        raise HTTPException(status_code=415, detail="Format de fichier non pris en charge dans l'atelier.")
    try:
        content = base64.b64decode(data["content"], validate=False).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=415, detail="Ce fichier n'est pas un texte UTF-8 lisible.") from None
    return {
        "name": data.get("name"),
        "path": data.get("path"),
        "sha": data.get("sha"),
        "size": data.get("size", 0),
        "html_url": data.get("html_url"),
        "content": content[:1_000_000],
        "truncated": len(content) > 1_000_000,
    }


def list_github_commit_checks(
    conn: Connection, actor: AuthUser, organization_id: UUID, owner: str, repo: str, commit_sha: str
) -> list[dict]:
    _validate_github_repo(owner, repo)
    import re
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", commit_sha):
        raise HTTPException(status_code=422, detail="Identifiant de commit invalide.")
    token = _github_workspace_token(conn, actor, organization_id)
    data = _github_api_get(token, f"/repos/{owner}/{repo}/commits/{commit_sha}/check-runs", {"per_page": 50})
    checks = data.get("check_runs", []) if isinstance(data, dict) else []
    return [{
        "id": item.get("id"),
        "name": item.get("name"),
        "status": item.get("status"),
        "conclusion": item.get("conclusion"),
        "html_url": item.get("html_url"),
        "started_at": item.get("started_at"),
        "completed_at": item.get("completed_at"),
        "output_title": ((item.get("output") or {}).get("title") or "")[:500],
        "output_summary": ((item.get("output") or {}).get("summary") or "")[:6000],
        "output_text": ((item.get("output") or {}).get("text") or "")[:6000],
    } for item in checks[:50] if isinstance(item, dict)]


def write_github_repository_file(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    owner: str,
    repo: str,
    path: str,
    expected_sha: str,
    content: str,
    commit_message: str,
) -> dict:
    """Commit direct sur la branche par défaut après confirmation humaine et contrôle anti-écrasement."""
    _validate_github_repo(owner, repo)
    _validate_workspace_path(path)
    if not expected_sha or len(expected_sha) > 100:
        raise HTTPException(status_code=422, detail="Référence de version manquante ou invalide.")
    if not isinstance(content, str) or len(content.encode("utf-8")) > 200_000:
        raise HTTPException(status_code=413, detail="Le fichier modifié dépasse la limite de 200 Ko.")
    message = " ".join((commit_message or "").split())
    if not message or len(message) > 120:
        raise HTTPException(status_code=422, detail="Le message de commit doit contenir entre 1 et 120 caractères.")

    token = _github_workspace_token(conn, actor, organization_id)
    repository = _github_api_get(token, f"/repos/{owner}/{repo}")
    branch = repository.get("default_branch") or "main"
    encoded_path = quote(path, safe="/")
    current = _github_api_get(token, f"/repos/{owner}/{repo}/contents/{encoded_path}", {"ref": branch})
    if not isinstance(current, dict) or current.get("type") != "file":
        raise HTTPException(status_code=422, detail="Le chemin ne désigne pas un fichier modifiable.")
    if current.get("sha") != expected_sha:
        raise HTTPException(status_code=409, detail="Le fichier a changé sur GitHub depuis son ouverture. Rechargez-le avant de proposer un nouveau commit.")
    if int(current.get("size") or 0) > 1_000_000:
        raise HTTPException(status_code=413, detail="Fichier source trop volumineux pour être modifié dans l'atelier.")

    payload = {
        "message": message,
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "sha": expected_sha,
        "branch": branch,
    }
    result = _github_api_put(token, f"/repos/{owner}/{repo}/contents/{encoded_path}", payload)
    commit = result.get("commit") or {}
    record_event(conn, organization_id, actor.id, "workspace.file_committed", {
        "provider": "github",
        "repository": f"{owner}/{repo}",
        "path": path,
        "branch": branch,
        "commit_sha": commit.get("sha"),
    })
    conn.commit()
    return {
        "repository": f"{owner}/{repo}",
        "path": path,
        "branch": branch,
        "commit_sha": commit.get("sha"),
        "commit_url": commit.get("html_url"),
        "content_sha": (result.get("content") or {}).get("sha"),
    }




def _github_agent_repository_context(
    token: str,
    repository: dict[str, Any],
    query: str = "",
) -> dict[str, Any]:
    """Build an evidence-led, bounded repository audit context for Atlas specialists.

    Inventory evidence and file-content evidence are deliberately kept separate:
    a path in the Git tree is not proof that its contents were read or validated.
    """
    import re

    full_name = str(repository.get("full_name") or "")
    owner, separator, name = full_name.partition("/")
    if not separator:
        return {}
    _validate_github_repo(owner, name)
    branch = str(repository.get("default_branch") or "main")[:120]
    base = f"/repos/{owner}/{name}"
    sections = [
        f"Repository: {full_name}",
        f"URL: {repository.get('html_url') or f'https://github.com/{full_name}'}",
        f"Description: {str(repository.get('description') or '')[:500]}",
        f"Default branch: {branch}",
        f"Primary language: {repository.get('language') or 'non renseignée'}",
        "MÉTHODE DE PREUVE: les chemins listés ci-dessous proviennent de l'arborescence Git. "
        "Seuls les fichiers explicitement marqués « CONTENU LU » ont été récupérés. "
        "Ne déduis jamais qu'un fichier est absent parce que son contenu n'a pas été lu.",
    ]

    readme_status = "non récupéré"
    try:
        readme = _github_api_get(token, f"{base}/readme", {"ref": branch})
        if isinstance(readme, dict) and readme.get("encoding") == "base64":
            content = base64.b64decode(readme.get("content") or "").decode("utf-8", errors="replace")
            if content.strip():
                sections.append("README — CONTENU LU (extrait):\n" + content[:2200])
                readme_status = "lu"
            else:
                readme_status = "vide"
        else:
            readme_status = "format non pris en charge"
    except (HTTPException, ValueError, UnicodeError) as exc:
        readme_status = f"échec de lecture ({getattr(exc, 'status_code', 'format/encodage')})"

    try:
        tree_data = _github_api_get(token, f"{base}/git/trees/{quote(branch, safe='')}", {"recursive": "1"})
        tree_available = isinstance(tree_data, dict) and isinstance(tree_data.get("tree"), list)
    except HTTPException as exc:
        tree_data = {}
        tree_available = False
        tree_error = f"HTTP {exc.status_code}"
    else:
        tree_error = ""
    tree = tree_data.get("tree", []) if tree_available else []
    visible_files: list[tuple[str, int]] = []
    for item in tree:
        if not isinstance(item, dict) or item.get("type") != "blob":
            continue
        path = str(item.get("path") or "")
        parts = [part.lower() for part in path.split("/")]
        workflow_definition = (
            len(parts) > 2 and parts[0] == ".github" and parts[1] == "workflows"
            and path.lower().endswith((".yml", ".yaml"))
        )
        if not path or (_workspace_path_is_protected(path) and not workflow_definition):
            continue
        if any(part in {"node_modules", ".next", "dist", "build", "vendor", "__pycache__", ".git"} for part in parts):
            continue
        visible_files.append((path, int(item.get("size") or 0)))

    path_sizes = {path: size for path, size in visible_files}
    path_set = set(path_sizes)
    sections.append(
        f"Inventaire Git: {len(visible_files)} fichiers visibles dans l'arborescence "
        f"(tree_truncated={bool(tree_data.get('truncated')) if tree_available else 'inconnu'})."
    )
    sections.append(f"README: {readme_status}.")
    if not tree_available:
        sections.append(
            f"ARBORESCENCE NON RÉCUPÉRÉE ({tree_error or 'réponse invalide'}): "
            "aucune conclusion d'absence de fichier ou de couverture du dépôt n'est autorisée."
        )
    elif tree_data.get("truncated"):
        sections.append(
            "ATTENTION: GitHub a tronqué l'arborescence récursive. "
            "Aucune conclusion d’absence de fichier n’est autorisée à partir de cet inventaire partiel; les absences ne peuvent pas être conclues."
        )

    top_level: dict[str, int] = {}
    for path in path_set:
        root = path.split("/", 1)[0]
        top_level[root] = top_level.get(root, 0) + 1
    if top_level:
        sections.append(
            "Répartition des fichiers par dossier racine: "
            + ", ".join(f"{key}={value}" for key, value in sorted(top_level.items()))
        )

    # Explicitly inventory the files a repository audit commonly needs to inspect.
    expected_groups = {
        "authentification": ["backend/app/auth.py", "backend/app/permissions.py"],
        "agents": [
            "backend/app/agents/base.py", "backend/app/agents/factory.py",
            "backend/app/agents/llm.py", "backend/app/agents/specialists.py",
        ],
        "API": ["backend/app/routes.py", "backend/app/main.py"],
        "orchestration": ["backend/app/orchestrator/planner.py", "backend/app/orchestrator/graph.py"],
        "tests": ["backend/tests/conftest.py"],
        "frontend": ["frontend/package.json", "frontend/next.config.js", "frontend/next.config.mjs"],
    }
    inventory_lines = []
    for group, paths in expected_groups.items():
        found = [path for path in paths if path in path_set]
        absent = [path for path in paths if path not in path_set]
        inventory_lines.append(
            f"- {group}: présents dans l'arborescence: {', '.join(found) if found else 'aucun'}; "
            f"non repérés dans l'arborescence reçue: {', '.join(absent) if absent else 'aucun'}"
        )
    sections.append("Vérification de présence (arborescence uniquement, pas une validation du contenu):\n" + "\n".join(inventory_lines))

    migration_paths = sorted(
        (path for path in path_set if path.startswith("supabase/migrations/")),
        reverse=True,
    )
    workflow_paths = sorted(path for path in path_set if path.startswith(".github/workflows/"))
    test_paths = sorted(
        path for path in path_set
        if path.startswith("backend/tests/") and (
            path.endswith("conftest.py")
            or any(term in path.lower() for term in ("auth", "permission", "concurr", "idempot", "connector", "planner"))
        )
    )
    sections.append(
        f"Inventaire complémentaire: {len(migration_paths)} migrations Supabase; "
        f"{len(workflow_paths)} workflows GitHub Actions; {len(test_paths)} fichiers de tests pertinents."
    )
    if migration_paths:
        sections.append("Migrations présentes (noms, 12 plus récentes):\n" + "\n".join(f"- {p}" for p in migration_paths[:12]))
    if workflow_paths:
        sections.append("Workflows présents:\n" + "\n".join(f"- {p}" for p in workflow_paths[:20]))
    if test_paths:
        sections.append("Tests pertinents présents:\n" + "\n".join(f"- {p}" for p in test_paths[:24]))

    manifest_names = {
        "package.json", "pyproject.toml", "requirements.txt", "requirements.lock",
        "composer.json", "go.mod", "cargo.toml", "pom.xml", "build.gradle",
        "next.config.js", "next.config.mjs", "vite.config.ts", "tsconfig.json",
    }
    groups: list[tuple[str, list[str]]] = [
        ("manifests", sorted(
            (p for p in path_set if p.rsplit("/", 1)[-1].lower() in manifest_names),
            key=lambda p: (p.count("/"), p.lower()),
        )[:2]),
        ("authentification et autorisations", [p for p in (
            "backend/app/auth.py", "backend/app/permissions.py",
        ) if p in path_set]),
        ("agents", [p for p in (
            "backend/app/agents/base.py", "backend/app/agents/factory.py",
            "backend/app/agents/llm.py", "backend/app/agents/specialists.py",
        ) if p in path_set]),
        ("API et orchestration", [p for p in (
            "backend/app/main.py", "backend/app/routes.py",
            "backend/app/orchestrator/planner.py",
        ) if p in path_set]),
        ("tests", [p for p in (
            "backend/tests/conftest.py", "backend/tests/test_auth.py",
            "backend/tests/test_connector_action_idempotency.py",
        ) if p in path_set]),
        ("migrations", migration_paths[:1]),
        ("CI", workflow_paths[:1]),
        ("frontend", [p for p in (
            "frontend/package.json", "frontend/src/app/page.tsx", "src/app/page.tsx", "app/page.tsx",
            "frontend/app/page.tsx", "frontend/src/app/layout.tsx", "frontend/app/layout.tsx",
        ) if p in path_set][:2]),
    ]

    selected: list[str] = []
    for _, candidates in groups:
        for path in candidates:
            if path not in selected and path_sizes.get(path, 0) <= 60_000:
                selected.append(path)
    # Query-matched source files can supplement the standard audit profile.
    query_terms = {
        word for word in re.findall(r"[a-z0-9_-]{4,}", query.casefold())
        if word not in {"analyse", "analyser", "audit", "depot", "repository", "github"}
    }
    if query_terms:
        extra = [
            path for path, size in visible_files
            if size <= 35_000 and path not in selected
            and path.lower().endswith((".py", ".ts", ".tsx", ".js", ".jsx", ".sql", ".yml", ".yaml"))
            and any(term in path.casefold() for term in query_terms)
        ]
        selected.extend(sorted(extra)[:2])
    selected = selected[:17]

    read_files: list[str] = []
    failed_files: list[str] = []
    remaining_budget = 11_000
    for path in selected:
        if remaining_budget <= 0:
            break
        try:
            file_data = _github_api_get(token, f"{base}/contents/{quote(path, safe='/')}", {"ref": branch})
            if not isinstance(file_data, dict) or file_data.get("encoding") != "base64":
                failed_files.append(f"{path} (format de contenu non pris en charge)")
                continue
            content = base64.b64decode(file_data.get("content") or "").decode("utf-8", errors="replace")
            if not content.strip():
                failed_files.append(f"{path} (vide)")
                continue
            allowance = min(650, remaining_budget)
            excerpt = content[:allowance]
            sections.append(f"FICHIER {path} — CONTENU LU ({min(len(content), allowance)} caractères):\n{excerpt}")
            read_files.append(path)
            remaining_budget -= len(excerpt)
        except (HTTPException, ValueError, UnicodeError) as exc:
            failed_files.append(f"{path} (HTTP {getattr(exc, 'status_code', 'lecture/encodage')})")

    sections.append(
        f"PREUVES DE LECTURE: {len(read_files)} fichiers lus sur {len(selected)} sélectionnés. "
        "Fichiers lus: " + (", ".join(read_files) if read_files else "aucun")
    )
    if failed_files:
        sections.append("Fichiers sélectionnés mais non récupérés: " + "; ".join(failed_files))
    sections.append(
        "RÈGLE D'AUDIT: une absence ne peut être affirmée que si l'arborescence complète a été récupérée "
        "sans troncature et que le chemin n'y figure pas. Une propriété technique (sécurité, CI, tests, "
        "idempotence, observabilité) ne peut être déclarée présente ou absente qu'après lecture du code "
        "ou de la configuration correspondante. Un nom de fichier ou un README ne suffit pas."
    )

    excerpt = "\n\n".join(sections)[:18_000]
    return {
        "id": full_name,
        "title": f"Analyse du dépôt GitHub {full_name}",
        "url": repository.get("html_url") or f"https://github.com/{full_name}",
        "excerpt": excerpt,
    }

def _github_agent_search(token: str, query: str) -> list[dict[str, Any]]:
    """Resolve an explicit owner/repo or match a connected user's accessible repositories."""
    import re

    direct = re.search(r"(?:github\.com/)?([A-Za-z0-9_.-]{1,39})/([A-Za-z0-9_.-]{1,100})", query)
    if direct:
        owner, name = direct.group(1), direct.group(2).rstrip(".,;:)")
        _validate_github_repo(owner, name)
        repository = _github_api_get(token, f"/repos/{owner}/{name}")
        if not isinstance(repository, dict):
            return []
        return [_github_agent_repository_context(token, repository, query)]

    repositories = _github_api_get(token, "/user/repos", {
        "sort": "updated",
        "direction": "desc",
        "per_page": 100,
        "affiliation": "owner,collaborator,organization_member",
    })
    if not isinstance(repositories, list):
        return []
    query_tokens = {
        word for word in re.findall(r"[a-z0-9_-]{3,}", query.casefold())
        if word not in {
            "analyse", "analyser", "depot", "repository", "repo", "mon", "mes",
            "dans", "github", "please", "analyze", "analysez",
        }
    }
    ranked = []
    for repository in repositories:
        if not isinstance(repository, dict) or not repository.get("full_name"):
            continue
        searchable = " ".join([
            str(repository.get("full_name") or ""),
            str(repository.get("name") or ""),
            str(repository.get("description") or ""),
        ]).casefold()
        score = sum(
            2 if word in str(repository.get("name") or "").casefold() else 1
            for word in query_tokens if word in searchable
        )
        if score:
            ranked.append((score, repository))
    ranked.sort(key=lambda item: (-item[0], str(item[1].get("full_name") or "")))
    if not ranked:
        return [{
            "title": "Aucun dépôt GitHub correspondant",
            "url": "https://github.com",
            "excerpt": "Aucun dépôt accessible dans le compte GitHub connecté ne correspond au nom fourni. Vérifiez le nom du dépôt et les autorisations de l'application Harmonia.",
        }]
    return [_github_agent_repository_context(token, item, query) for _, item in ranked[:2]]


def _provider_search(provider: str, token: str, query: str) -> list[dict]:
    """Read-only provider tools. Never expose raw access tokens to agents or logs."""
    q = query.strip()[:300]
    if not q:
        return []
    if provider == "github":
        return _github_agent_search(token, q)
    if provider == "jira":
        try:
            details = json.loads(token)
            site_url = details["site_url"]
            email = details["email"]
            api_token = details["api_token"]
        except (ValueError, KeyError, TypeError):
            return []
        parsed = urlsplit(site_url)
        if parsed.scheme != "https" or not (parsed.hostname or "").lower().endswith(".atlassian.net"):
            return []
        escaped = q.replace("\\", "\\\\").replace('"', '\\"')
        jql = f'text ~ "{escaped}" ORDER BY updated DESC'
        with httpx.Client(timeout=18, auth=(email, api_token), headers={"Accept": "application/json"}) as jira_client:
            data = jira_client.get(
                f"{site_url}/rest/api/3/search/jql",
                params={"jql": jql, "maxResults": 5, "fields": "summary,status,project,updated"},
            )
            data.raise_for_status()
            issues = data.json().get("issues", [])
            return [{
                "title": f"{item.get('key', '')} {(item.get('fields') or {}).get('summary', 'Issue')}".strip(),
                "url": f"{site_url}/browse/{item.get('key')}" if item.get("key") else None,
                "excerpt": str(((item.get("fields") or {}).get("status") or {}).get("name") or "")[:1200],
            } for item in issues[:5]]
    if provider == "ayrshare":
        try:
            details = json.loads(token)
            primary_key = details["api_key"]
            profile_key = details.get("profile_key")
        except (ValueError, KeyError, TypeError):
            return []
        ayrshare_headers = {"Authorization": f"Bearer {primary_key}", "Accept": "application/json"}
        if profile_key:
            ayrshare_headers["Profile-Key"] = profile_key
        with httpx.Client(timeout=18, headers=ayrshare_headers) as ayrshare_client:
            data = ayrshare_client.get("https://api.ayrshare.com/api/user")
            data.raise_for_status()
            payload = data.json() or {}
            platforms = payload.get("activeSocialAccounts") or payload.get("activeSocialNetworks") or []
            if isinstance(platforms, dict):
                platforms = [name for name, active in platforms.items() if active]
            if not isinstance(platforms, list):
                platforms = []
            return [{
                "title": "Profil social Ayrshare",
                "url": None,
                "excerpt": "Réseaux connectés : " + ", ".join(str(item) for item in platforms[:20]),
            }]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    with httpx.Client(timeout=18, headers=headers) as client:
        if provider == "stripe":
            data = client.get("https://api.stripe.com/v1/customers/search", params={"query": q, "limit": 5})
            data.raise_for_status()
            return [{
                "title": x.get("name") or x.get("email") or x.get("id", "Client Stripe"),
                "url": f"https://dashboard.stripe.com/customers/{x.get('id')}" if x.get("id") else None,
                "excerpt": " — ".join(filter(None, [x.get("email"), x.get("description")]))[:1200],
            } for x in data.json().get("data", [])[:5]]
        if provider == "flutterwave":
            data = client.get(f"https://api.flutterwave.com/v3/transactions/{q}")
            data.raise_for_status()
            item = data.json().get("data") or {}
            return [{"title": f"Transaction Flutterwave {item.get('id', q)}", "url": None,
                     "excerpt": " — ".join(filter(None, [str(item.get("status") or ""), str(item.get("amount") or ""), str(item.get("currency") or ""), item.get("tx_ref") or ""]))[:1200]}] if item else []
        if provider == "paystack":
            data = client.get(f"https://api.paystack.co/transaction/{q}")
            data.raise_for_status()
            item = data.json().get("data") or {}
            return [{"title": f"Transaction Paystack {item.get('id', q)}", "url": None,
                     "excerpt": " — ".join(filter(None, [str(item.get("status") or ""), str(item.get("amount") or ""), item.get("currency") or "", item.get("reference") or ""]))[:1200]}] if item else []
        if provider == "hunter":
            data = client.get("https://api.hunter.io/v2/domain-search", params={"domain": q, "limit": 5, "api_key": token})
            data.raise_for_status()
            return [{"title": x.get("value") or "Adresse Hunter", "url": None,
                     "excerpt": " — ".join(filter(None, [x.get("first_name"), x.get("last_name"), x.get("position"), x.get("type")]))[:1200]} for x in data.json().get("data", {}).get("emails", [])[:5]]
        if provider == "resend":
            data = client.get(f"https://api.resend.com/emails/{q}")
            data.raise_for_status()
            item = data.json() or {}
            recipients = item.get("to") or []
            if isinstance(recipients, list):
                recipients = ", ".join(str(value) for value in recipients)
            return [{"title": f"Email Resend {item.get('id', q)}", "url": None,
                     "excerpt": " — ".join(filter(None, [item.get("from"), recipients, item.get("subject"), item.get("last_event")]))[:1200]}] if item else []
        if provider == "tavily":
            data = client.post(
                "https://api.tavily.com/search",
                json={"api_key": token, "query": q, "max_results": 5, "search_depth": "basic"},
            )
            data.raise_for_status()
            payload = data.json()
            return [{"title": x.get("title"), "url": x.get("url"), "excerpt": x.get("content", "")[:1200]} for x in payload.get("results", [])[:5]]
        if provider == "firecrawl":
            data = client.post(
                "https://api.firecrawl.dev/v1/search",
                json={"query": q, "limit": 5},
            )
            data.raise_for_status()
            payload = data.json()
            results = payload.get("data", payload.get("results", []))
            return [{"title": x.get("title"), "url": x.get("url"), "excerpt": (x.get("description") or x.get("markdown") or "")[:1200]} for x in results[:5]]
        if provider == "serper":
            data = client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": token, "Content-Type": "application/json"},
                json={"q": q, "num": 5},
            )
            data.raise_for_status()
            return [{"title": x.get("title"), "url": x.get("link"), "excerpt": x.get("snippet", "")[:1200]} for x in data.json().get("organic", [])[:5]]
        if provider == "apollo":
            data = client.post(
                "https://api.apollo.io/api/v1/mixed_people/api_search",
                headers={"X-Api-Key": token, "Content-Type": "application/json"},
                json={"q_keywords": q, "page": 1, "per_page": 5},
            )
            data.raise_for_status()
            payload = data.json()
            return [{
                "title": " ".join(filter(None, [x.get("first_name"), x.get("last_name")])) or "Contact Apollo",
                "url": x.get("linkedin_url"),
                "excerpt": " — ".join(filter(None, [x.get("title"), (x.get("organization") or {}).get("name")]))[:1200],
            } for x in payload.get("people", [])[:5]]
        if provider == "linear":
            data = client.post(
                "https://api.linear.app/graphql",
                json={
                    "query": "query SearchIssues($term: String!) { issueSearch(query: $term) { nodes { identifier title url description } } }",
                    "variables": {"term": q},
                },
            )
            data.raise_for_status()
            payload = data.json()
            issues = (payload.get("data") or {}).get("issueSearch", {}).get("nodes", [])
            return [{"title": f"{x.get('identifier', '')} {x.get('title', 'Issue')}".strip(), "url": x.get("url"), "excerpt": (x.get("description") or "")[:1200]} for x in issues[:5]]
        if provider == "google_drive":
            safe = q.replace("\\", "\\\\").replace("'", "\\'")
            data = client.get("https://www.googleapis.com/drive/v3/files", params={
                "q": f"trashed = false and (name contains '{safe}' or fullText contains '{safe}')",
                "pageSize": 5, "orderBy": "modifiedTime desc",
                "fields": "files(id,name,mimeType,webViewLink,modifiedTime)",
            }).json()
            return [{"id": x.get("id"), "title": x.get("name"), "url": x.get("webViewLink"), "excerpt": x.get("mimeType", "")} for x in data.get("files", [])]
        if provider == "gmail":
            listing = client.get("https://gmail.googleapis.com/gmail/v1/users/me/messages", params={"q": q, "maxResults": 5}).json()
            found = []
            for item in listing.get("messages", [])[:5]:
                detail = client.get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{item['id']}", params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]}).json()
                headers_meta = {h.get("name"): h.get("value") for h in detail.get("payload", {}).get("headers", [])}
                found.append({"id": item["id"], "title": headers_meta.get("Subject", "E-mail"), "url": f"https://mail.google.com/mail/u/0/#all/{item['id']}", "excerpt": f"{headers_meta.get('From','')} — {detail.get('snippet','')}"[:1200]})
            return found
        if provider == "google_calendar":
            data = client.get("https://www.googleapis.com/calendar/v3/calendars/primary/events", params={"q": q, "maxResults": 5, "orderBy": "startTime", "singleEvents": "true"}).json()
            return [{"id": x.get("id"), "title": x.get("summary", "Événement"), "url": x.get("htmlLink"), "excerpt": f"{x.get('start',{}).get('dateTime') or x.get('start',{}).get('date','')} — {x.get('description','')}"[:1200]} for x in data.get("items", [])]
        if provider == "microsoft_365":
            graph = "https://graph.microsoft.com/v1.0"
            found: list[dict] = []

            # Outlook: Graph requires ConsistencyLevel for message $search.
            try:
                mail = client.get(
                    f"{graph}/me/messages",
                    params={
                        "$search": f'"{q}"',
                        "$top": 5,
                        "$select": "id,subject,from,receivedDateTime,bodyPreview,webLink",
                    },
                    headers={"ConsistencyLevel": "eventual"},
                )
                mail.raise_for_status()
                for item in mail.json().get("value", [])[:5]:
                    sender = item.get("from", {}).get("emailAddress", {}).get("address", "")
                    found.append({
                        "title": item.get("subject") or "E-mail Outlook",
                        "url": item.get("webLink"),
                        "excerpt": f"{sender} — {item.get('bodyPreview', '')}"[:1200],
                    })
            except httpx.HTTPStatusError:
                # A missing delegated permission for one Microsoft product must not
                # prevent results from the other Microsoft 365 products.
                pass

            # OneDrive: search files in the signed-in user's drive.
            try:
                safe = q.replace("'", "''")
                encoded_query = quote(safe, safe="")
                drive = client.get(
                    f"{graph}/me/drive/root/search(q='{encoded_query}')",
                    params={"$top": 5, "$select": "id,name,webUrl,lastModifiedDateTime,file,folder"},
                )
                drive.raise_for_status()
                for item in drive.json().get("value", [])[:5]:
                    kind = "Dossier" if item.get("folder") is not None else "Fichier"
                    found.append({
                        "title": item.get("name") or "Élément OneDrive",
                        "url": item.get("webUrl"),
                        "excerpt": f"{kind} OneDrive — modifié {item.get('lastModifiedDateTime', '')}"[:1200],
                    })
            except httpx.HTTPStatusError:
                pass

            # Calendar: search a bounded window and filter locally; no calendar writes.
            try:
                now = datetime.now(timezone.utc)
                calendar = client.get(
                    f"{graph}/me/calendarView",
                    params={
                        "startDateTime": (now - timedelta(days=90)).isoformat(),
                        "endDateTime": (now + timedelta(days=365)).isoformat(),
                        "$top": 50,
                        "$select": "id,subject,start,end,bodyPreview,webLink,location",
                        "$orderby": "start/dateTime",
                    },
                )
                calendar.raise_for_status()
                needle = q.casefold()
                for item in calendar.json().get("value", []):
                    location = item.get("location", {}).get("displayName", "")
                    preview = item.get("bodyPreview", "")
                    subject = item.get("subject", "")
                    if needle not in f"{subject} {location} {preview}".casefold():
                        continue
                    start = item.get("start", {}).get("dateTime", "")
                    found.append({
                        "title": subject or "Événement Outlook",
                        "url": item.get("webLink"),
                        "excerpt": f"{start} — {location} — {preview}"[:1200],
                    })
                    if len(found) >= 15:
                        break
            except httpx.HTTPStatusError:
                pass
            return found[:15]
        if provider == "slack":
            data = client.get("https://slack.com/api/search.messages", params={"query": q, "count": 5, "highlight": "false"}).json()
            if not data.get("ok"):
                return []
            return [{"title": x.get("channel", {}).get("name", "Slack"), "url": x.get("permalink"), "excerpt": x.get("text", "")[:1200]} for x in data.get("messages", {}).get("matches", [])]
        if provider == "notion":
            data = client.post("https://api.notion.com/v1/search", headers={"Notion-Version": "2022-06-28"}, json={"query": q, "page_size": 5}).json()
            return [{"title": x.get("title", [{}])[0].get("plain_text", "Page Notion") if isinstance(x.get("title"), list) else x.get("url", "Page Notion"), "url": x.get("url"), "excerpt": x.get("url", "")} for x in data.get("results", [])]
        if provider == "hubspot":
            data = client.post("https://api.hubapi.com/crm/v3/objects/contacts/search", json={"query": q, "limit": 5, "properties": ["firstname", "lastname", "email", "company"]}).json()
            return [{"title": " ".join([x.get("properties", {}).get("firstname", ""), x.get("properties", {}).get("lastname", "")]).strip() or "Contact", "url": f"https://app.hubspot.com/contacts/{data.get('portalId','')}/record/0-1/{x.get('id')}", "excerpt": str(x.get("properties", {}))[:1200]} for x in data.get("results", [])]
        if provider == "github":
            found: list[dict] = []
            # Read-only discovery: repositories, source files and issues.
            repositories = client.get("https://api.github.com/search/repositories", params={"q": q, "per_page": 3, "sort": "updated"}).json()
            found.extend({
                "title": f"Dépôt : {x.get('full_name', 'repository')}",
                "url": x.get("html_url"),
                "excerpt": (x.get("description") or "Dépôt GitHub")[:1200],
            } for x in repositories.get("items", []))
            code = client.get("https://api.github.com/search/code", params={"q": q, "per_page": 5}).json()
            found.extend({
                "title": f"Code : {x.get('repository', {}).get('full_name', 'repository')}/{x.get('path', '')}",
                "url": x.get("html_url"),
                "excerpt": f"Fichier : {x.get('path', '')}",
            } for x in code.get("items", []))
            issues = client.get("https://api.github.com/search/issues", params={"q": q, "per_page": 3, "sort": "updated"}).json()
            found.extend({
                "title": x.get("title"),
                "url": x.get("html_url"),
                "excerpt": (x.get("body") or "")[:1200],
            } for x in issues.get("items", []))
            return found[:10]
    return []


def _refresh_access_token(conn: Connection, connection_id: UUID, provider: str, refresh_ciphertext: bytes) -> tuple[str, datetime] | None:
    if provider not in {"google_drive", "gmail", "google_calendar", "microsoft_365", "slack", "hubspot"}:
        return None
    settings = get_settings()
    client_attr, secret_attr = OAUTH[provider]["client"]
    client_id, client_secret = getattr(settings, client_attr), getattr(settings, secret_attr)
    if not client_id or not client_secret:
        return None
    aad = str(connection_id).encode()
    refresh = decrypt_token(bytes(refresh_ciphertext), associated_data=aad)
    try:
        response = httpx.post(
            OAUTH[provider]["token"],
            data={"grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id, "client_secret": client_secret},
            headers={"Accept": "application/json"},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
        access = payload.get("access_token")
        if not access:
            return None
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(payload.get("expires_in", 3600)))
        access_cipher = encrypt_token(access, associated_data=aad)
        new_refresh = payload.get("refresh_token")
        refresh_cipher = encrypt_token(new_refresh, associated_data=aad) if new_refresh else refresh_ciphertext
        conn.execute(
            """update public.connector_credentials
               set access_token_ciphertext=%s, refresh_token_ciphertext=%s, expires_at=%s, updated_at=now()
               where connection_id=%s""",
            (access_cipher, refresh_cipher, expires_at, connection_id),
        )
        conn.commit()
        return access, expires_at
    except Exception:
        return None


def search_available_sources(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    query: str,
    agent_key: str | None = None,
    provider_filter: set[str] | None = None,
) -> list[dict]:
    """Search connected providers in read-only mode, filtered by the specialist allowlist."""
    if get_active_membership(conn, actor.id, organization_id) is None:
        return []
    rows = conn.execute(
        """select id,provider,scope,owner_user_id,granted_scopes
           from public.connector_connections
           where organization_id=%s and status='connected'
             and (scope='organization' or owner_user_id=%s)
           order by provider, case when scope='personal' then 0 else 1 end, updated_at desc""",
        (organization_id, actor.id),
    ).fetchall()
    results: list[dict] = []
    seen_providers: set[str] = set()
    for row in rows:
        provider = row["provider"]
        seen_providers.add(provider)
        if provider_filter is not None and provider not in provider_filter:
            continue
        if agent_key is not None and not agent_can_access_connector(agent_key, provider):
            continue
        required = {
            "google_drive": "https://www.googleapis.com/auth/drive.readonly",
            "gmail": "https://www.googleapis.com/auth/gmail.readonly",
            "google_calendar": "https://www.googleapis.com/auth/calendar.events",
            "microsoft_365": "Mail.Read",
            "slack": "search:read",
            "notion": "read_content",
            "hubspot": "crm.objects.contacts.read",
            "github": "repo",
        }.get(provider)
        if required and required not in (row["granted_scopes"] or []):
            if provider == "github":
                results.append({
                    "provider": "github", "connection_scope": row["scope"],
                    "title": "GitHub : autorisation de dépôt manquante", "url": None,
                    "excerpt": "La connexion GitHub ne possède pas le scope repo nécessaire pour lire ce dépôt. Reconnectez GitHub et accordez l'accès aux dépôts concernés.",
                    "status": "unavailable",
                })
            continue
        cred = conn.execute(
            "select access_token_ciphertext,refresh_token_ciphertext,expires_at from public.connector_credentials where connection_id=%s",
            (row["id"],),
        ).fetchone()
        if not cred:
            if provider == "github":
                results.append({
                    "provider": "github", "connection_scope": row["scope"],
                    "title": "GitHub : identifiants de connexion manquants", "url": None,
                    "excerpt": "La connexion GitHub est marquée comme active, mais aucun jeton associé n'est disponible. Reconnectez GitHub dans Harmonia.",
                    "status": "unavailable",
                })
            continue
        try:
            if cred["expires_at"] and cred["expires_at"] <= datetime.now(timezone.utc):
                if not cred["refresh_token_ciphertext"]:
                    if provider == "github":
                        results.append({
                            "provider": "github", "connection_scope": row["scope"],
                            "title": "GitHub : session expirée", "url": None,
                            "excerpt": "La session GitHub a expiré et ne peut pas être renouvelée automatiquement. Reconnectez GitHub.",
                            "status": "unavailable",
                        })
                    continue
                refreshed = _refresh_access_token(conn, row["id"], provider, bytes(cred["refresh_token_ciphertext"]))
                if not refreshed:
                    if provider == "github":
                        results.append({
                            "provider": "github", "connection_scope": row["scope"],
                            "title": "GitHub : renouvellement impossible", "url": None,
                            "excerpt": "La session GitHub n'a pas pu être renouvelée. Reconnectez GitHub et réessayez.",
                            "status": "unavailable",
                        })
                    continue
                token = refreshed[0]
            else:
                token = decrypt_token(bytes(cred["access_token_ciphertext"]), associated_data=str(row["id"]).encode())
            found = _provider_search(provider, token, query)
            for item in found[:5]:
                excerpt_limit = 18_000 if provider == "github" else 1_200
                results.append({
                    "provider": provider,
                    "connection_scope": row["scope"],
                    "provider_id": item.get("id"),
                    "title": item.get("title"),
                    "url": item.get("url"),
                    "excerpt": item.get("excerpt", "")[:excerpt_limit],
                    "status": "connected",
                })
        except HTTPException as exc:
            # Une connexion GitHub liée mais sans accès au dépôt doit être visible par l'agent,
            # pas silencieusement confondue avec une recherche sans résultat.
            if provider == "github":
                results.append({
                    "provider": provider,
                    "connection_scope": row["scope"],
                    "title": "GitHub : accès au dépôt impossible",
                    "url": None,
                    "excerpt": str(exc.detail)[:700],
                    "status": "unavailable",
                })
        except Exception:
            # Un provider défaillant ne bloque jamais la mission et aucun secret n'est logué.
            if provider == "github":
                results.append({
                    "provider": provider,
                    "connection_scope": row["scope"],
                    "title": "GitHub : erreur de lecture",
                    "url": None,
                    "excerpt": "La connexion GitHub n'a pas permis de lire ce dépôt. Vérifiez l'accès au dépôt et reconnectez GitHub si nécessaire.",
                    "status": "unavailable",
                })
    if (
        agent_key is not None
        and agent_can_access_connector(agent_key, "github")
        and (provider_filter is None or "github" in provider_filter)
        and "github" not in seen_providers
    ):
        results.append({
            "provider": "github",
            "title": "GitHub non connecté",
            "url": None,
            "excerpt": "Aucune connexion GitHub active n'est disponible pour cette organisation ou cet utilisateur. Connectez GitHub dans les paramètres Harmonia.",
            "status": "unavailable",
        })
    return results[:20]


def _action_access_token(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    connection_owner_user_id: UUID,
    provider: str,
    required_scope: str,
) -> tuple[str, UUID]:
    if get_active_membership(conn, actor.id, organization_id) is None:
        raise HTTPException(status_code=404, detail="Organisation introuvable.")
    if get_active_membership(conn, connection_owner_user_id, organization_id) is None:
        raise HTTPException(status_code=403, detail="Le demandeur n'est plus membre de cette organisation.")

    row = conn.execute(
        """
        select c.id, c.granted_scopes, cr.access_token_ciphertext,
               cr.refresh_token_ciphertext, cr.expires_at
        from public.connector_connections c
        join public.connector_credentials cr on cr.connection_id=c.id
        where c.organization_id=%s and c.provider=%s and c.status='connected'
          and (c.scope='organization' or c.owner_user_id=%s)
          and c.granted_scopes @> ARRAY[%s]::text[]
        order by case when c.scope='personal' then 0 else 1 end, c.updated_at desc
        limit 1
        """,
        (organization_id, provider, connection_owner_user_id, required_scope),
    ).fetchone()
    if row is None:
        existing = conn.execute(
            """
            select 1 from public.connector_connections
            where organization_id=%s and provider=%s and status='connected'
              and (scope='organization' or owner_user_id=%s)
            limit 1
            """,
            (organization_id, provider, connection_owner_user_id),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=403, detail=f"Reconnectez {provider} pour accorder l'autorisation d'écriture requise.")
        raise HTTPException(status_code=409, detail=f"Connectez {provider} avant de demander cette action.")

    connection_id = row["id"]
    if row["expires_at"] and row["expires_at"] <= datetime.now(timezone.utc):
        if not row["refresh_token_ciphertext"]:
            raise HTTPException(status_code=403, detail=f"La session {provider} a expiré. Reconnectez le compte.")
        refreshed = _refresh_access_token(conn, connection_id, provider, bytes(row["refresh_token_ciphertext"]))
        if not refreshed:
            raise HTTPException(status_code=503, detail=f"Impossible de renouveler l'accès {provider}.")
        token = refreshed[0]
    else:
        try:
            token = decrypt_token(bytes(row["access_token_ciphertext"]), associated_data=str(connection_id).encode())
        except Exception:
            raise HTTPException(status_code=503, detail=f"Impossible de déchiffrer la connexion {provider}.") from None
    return token, connection_id


def _check_provider_response(response: httpx.Response, provider: str) -> dict:
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=403, detail=f"{provider} a refusé l'action. Reconnectez le compte et vérifiez les autorisations.")
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail=f"La ressource demandée n'existe plus dans {provider}.")
    if response.status_code >= 500 or response.status_code == 429:
        raise HTTPException(status_code=502, detail=f"{provider} n'a pas confirmé le résultat. Vérifiez le compte avant toute nouvelle tentative.")
    if not 200 <= response.status_code < 300:
        raise HTTPException(status_code=422, detail=f"{provider} a refusé les données de l'action.")
    if response.status_code == 204 or not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        return {}


def _execute_gmail_action(token: str, connection_id: UUID, action: dict[str, Any]) -> dict[str, Any]:
    from email.message import EmailMessage
    import base64
    import re

    recipients, cc, bcc = action.get("to"), action.get("cc") or [], action.get("bcc") or []
    subject, body = action.get("subject"), action.get("body")
    if (
        not isinstance(recipients, list) or not recipients or len(recipients) > 10
        or not isinstance(cc, list) or len(cc) > 10
        or not isinstance(bcc, list) or len(bcc) > 10
        or not isinstance(subject, str) or not subject.strip() or len(subject) > 998 or "\r" in subject or "\n" in subject
        or not isinstance(body, str) or not body.strip() or len(body) > 30000
    ):
        raise HTTPException(status_code=422, detail="Le contenu de l'e-mail est incomplet ou invalide.")
    addresses = recipients + cc + bcc
    if any(not isinstance(address, str) or not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", address.strip()) for address in addresses):
        raise HTTPException(status_code=422, detail="Une adresse e-mail est invalide.")

    message = EmailMessage()
    message["To"] = ", ".join(recipients)
    if cc:
        message["Cc"] = ", ".join(cc)
    if bcc:
        message["Bcc"] = ", ".join(bcc)
    message["Subject"] = subject.strip()
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode().rstrip("=")
    operation = action["operation"]
    endpoint = (
        "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
        if operation == "create_draft"
        else "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
    )
    payload = {"message": {"raw": raw}} if operation == "create_draft" else {"raw": raw}
    try:
        response = httpx.post(
            endpoint,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json=payload,
            timeout=httpx.Timeout(25.0, connect=5.0),
        )
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Gmail n'a pas confirmé le résultat. Vérifiez la boîte d'envoi avant toute nouvelle tentative.") from None
    result = _check_provider_response(response, "Gmail")
    return {
        "executed": True, "provider": "gmail", "operation": operation,
        "provider_id": result.get("id") or result.get("message", {}).get("id"),
        "thread_id": result.get("threadId") or result.get("message", {}).get("threadId"),
        "connection_id": str(connection_id),
    }


def _drive_multipart_body(metadata: dict[str, Any], mime_type: str, content: str) -> tuple[str, bytes]:
    boundary = f"harmonia_{secrets.token_hex(16)}"
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(metadata, ensure_ascii=False)}\r\n"
        f"--{boundary}\r\nContent-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8") + content.encode("utf-8") + f"\r\n--{boundary}--".encode("ascii")
    return boundary, body


def _drive_file_created_by_harmonia(conn: Connection, connection_id: UUID, file_id: str) -> bool:
    row = conn.execute(
        """
        select 1 from public.connector_action_executions
        where status='succeeded'
          and result->>'provider'='google_drive'
          and result->>'operation'='create_file'
          and result->>'provider_id'=%s
          and result->>'connection_id'=%s
        limit 1
        """,
        (file_id, str(connection_id)),
    ).fetchone()
    return row is not None


def _execute_drive_action(conn: Connection, token: str, connection_id: UUID, action: dict[str, Any]) -> dict[str, Any]:
    operation = action["operation"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if operation == "create_file":
        name, content = action.get("name"), action.get("content")
        mime_type = action.get("mime_type") or "text/plain"
        if not isinstance(name, str) or not name.strip() or len(name) > 255 or not isinstance(content, str) or len(content) > 500000:
            raise HTTPException(status_code=422, detail="Le nom ou le contenu du fichier est invalide.")
        if mime_type not in {"text/plain", "text/markdown", "text/csv", "application/json"}:
            raise HTTPException(status_code=422, detail="Type de fichier non autorisé.")
        boundary, body = _drive_multipart_body({"name": name.strip()}, mime_type, content)
        url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,mimeType,webViewLink"
        try:
            response = httpx.post(
                url, headers={**headers, "Content-Type": f"multipart/related; boundary={boundary}"},
                content=body, timeout=httpx.Timeout(25.0, connect=5.0),
            )
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Google Drive n'a pas confirmé la création. Vérifiez Drive avant toute nouvelle tentative.") from None
        result = _check_provider_response(response, "Google Drive")
    elif operation == "update_file":
        file_id, content = action.get("file_id"), action.get("content")
        mime_type = action.get("mime_type") or "text/plain"
        if not isinstance(file_id, str) or not file_id.strip() or not isinstance(content, str) or len(content) > 500000:
            raise HTTPException(status_code=422, detail="L'identifiant ou le contenu du fichier est invalide.")
        if not _drive_file_created_by_harmonia(conn, connection_id, file_id):
            raise HTTPException(status_code=403, detail="Pour limiter l'accès Drive, Harmonia ne peut modifier que les fichiers qu'il a lui-même créés.")
        if mime_type not in {"text/plain", "text/markdown", "text/csv", "application/json"}:
            raise HTTPException(status_code=422, detail="Type de fichier non autorisé.")
        metadata = {"name": action["name"].strip()} if isinstance(action.get("name"), str) and action["name"].strip() else {}
        boundary, body = _drive_multipart_body(metadata, mime_type, content)
        url = f"https://www.googleapis.com/upload/drive/v3/files/{quote(file_id, safe='')}?uploadType=multipart&fields=id,name,mimeType,webViewLink"
        try:
            response = httpx.patch(
                url, headers={**headers, "Content-Type": f"multipart/related; boundary={boundary}"},
                content=body, timeout=httpx.Timeout(25.0, connect=5.0),
            )
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Google Drive n'a pas confirmé la modification. Vérifiez le fichier avant toute nouvelle tentative.") from None
        result = _check_provider_response(response, "Google Drive")
    elif operation == "delete_file":
        file_id = action.get("file_id")
        if not isinstance(file_id, str) or not file_id.strip():
            raise HTTPException(status_code=422, detail="L'identifiant du fichier est invalide.")
        if not _drive_file_created_by_harmonia(conn, connection_id, file_id):
            raise HTTPException(status_code=403, detail="Pour limiter l'accès Drive, Harmonia ne peut supprimer que les fichiers qu'il a lui-même créés.")
        try:
            response = httpx.delete(
                f"https://www.googleapis.com/drive/v3/files/{quote(file_id, safe='')}",
                headers=headers, timeout=httpx.Timeout(25.0, connect=5.0),
            )
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Google Drive n'a pas confirmé la suppression. Vérifiez Drive avant toute nouvelle tentative.") from None
        result = _check_provider_response(response, "Google Drive")
        result = {**result, "id": file_id}
    else:
        raise HTTPException(status_code=422, detail="Opération Google Drive non autorisée.")

    return {
        "executed": True, "provider": "google_drive", "operation": operation,
        "provider_id": result.get("id"), "name": result.get("name"),
        "url": result.get("webViewLink"), "connection_id": str(connection_id),
    }


def _validate_calendar_range(start: str, end: str) -> None:
    try:
        start_at = datetime.fromisoformat(start.replace("Z", "+00:00"))
        end_at = datetime.fromisoformat(end.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=422, detail="Les dates de l'événement doivent être au format ISO.") from None
    if start_at.tzinfo is None or end_at.tzinfo is None or start_at >= end_at:
        raise HTTPException(status_code=422, detail="L'événement doit avoir un début et une fin avec fuseau horaire.")


def _execute_calendar_action(token: str, connection_id: UUID, action: dict[str, Any]) -> dict[str, Any]:
    operation = action["operation"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    base = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    if operation == "create_event":
        summary, start, end, time_zone = action.get("summary"), action.get("start"), action.get("end"), action.get("time_zone")
        if not all(isinstance(value, str) and value.strip() for value in (summary, start, end, time_zone)):
            raise HTTPException(status_code=422, detail="Titre, dates et fuseau horaire sont obligatoires.")
        _validate_calendar_range(start, end)
        payload: dict[str, Any] = {
            "summary": summary.strip(),
            "start": {"dateTime": start, "timeZone": time_zone},
            "end": {"dateTime": end, "timeZone": time_zone},
        }
        if action.get("description"):
            payload["description"] = action["description"][:8000]
        if action.get("attendees"):
            payload["attendees"] = [{"email": email} for email in action["attendees"]]
        url, method = base, httpx.post
    elif operation == "update_event":
        event_id = action.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip():
            raise HTTPException(status_code=422, detail="L'identifiant de l'événement est obligatoire.")
        payload = {}
        if action.get("summary") is not None:
            payload["summary"] = action["summary"]
        if action.get("description") is not None:
            payload["description"] = action["description"][:8000]
        if action.get("start") is not None:
            start = action["start"]
            _validate_calendar_range(start, action["end"]) if action.get("end") else None
            payload["start"] = {"dateTime": start, **({"timeZone": action["time_zone"]} if action.get("time_zone") else {})}
        if action.get("end") is not None:
            end = action["end"]
            _validate_calendar_range(action["start"], end) if action.get("start") else None
            payload["end"] = {"dateTime": end, **({"timeZone": action["time_zone"]} if action.get("time_zone") else {})}
        # AgentActionProposal fournit une liste vide par défaut. Ne pas interpréter
        # cette valeur par défaut comme une demande de supprimer les participants.
        if action.get("attendees"):
            payload["attendees"] = [{"email": email} for email in action["attendees"]]
        if not payload:
            raise HTTPException(status_code=422, detail="Aucun champ de l'événement à modifier.")
        url, method = f"{base}/{quote(event_id, safe='')}", httpx.patch
    elif operation == "delete_event":
        event_id = action.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip():
            raise HTTPException(status_code=422, detail="L'identifiant de l'événement est obligatoire.")
        url, method, payload = f"{base}/{quote(event_id, safe='')}", httpx.delete, None
    else:
        raise HTTPException(status_code=422, detail="Opération Google Calendar non autorisée.")

    try:
        response = method(
            url, headers={**headers, "Content-Type": "application/json"},
            json=payload, timeout=httpx.Timeout(25.0, connect=5.0),
        )
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Google Calendar n'a pas confirmé le résultat. Vérifiez le calendrier avant toute nouvelle tentative.") from None
    result = _check_provider_response(response, "Google Calendar")
    return {
        "executed": True, "provider": "google_calendar", "operation": operation,
        "provider_id": result.get("id") or action.get("event_id"),
        "url": result.get("htmlLink"), "connection_id": str(connection_id),
    }


def execute_agent_action(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    agent_key: str,
    action: dict[str, Any],
    connection_owner_user_id: UUID,
) -> dict[str, Any]:
    """Exécute une action externe déjà approuvée, avec contrôle d'accès et idempotence."""
    from pydantic import ValidationError
    from app.agents.base import AgentActionProposal

    try:
        proposal = AgentActionProposal.model_validate(action)
    except (ValidationError, TypeError):
        raise HTTPException(status_code=422, detail="Action externe invalide ou incomplète.") from None
    action = proposal.model_dump(exclude_none=True)
    provider, operation = proposal.provider, proposal.operation
    if not agent_can_execute_connector_action(agent_key, provider, operation):
        raise HTTPException(status_code=403, detail=f"L'agent {agent_key} n'est pas autorisé à exécuter {provider}.{operation}.")

    required_scopes = {
        "gmail": "https://www.googleapis.com/auth/gmail.compose",
        "google_drive": "https://www.googleapis.com/auth/drive.file",
        "google_calendar": "https://www.googleapis.com/auth/calendar.events",
    }
    token, connection_id = _action_access_token(
        conn, actor, organization_id, connection_owner_user_id, provider, required_scopes[provider]
    )
    if provider == "gmail":
        return _execute_gmail_action(token, connection_id, action)
    if provider == "google_drive":
        return _execute_drive_action(conn, token, connection_id, action)
    if provider == "google_calendar":
        return _execute_calendar_action(token, connection_id, action)
    raise HTTPException(status_code=422, detail="Fournisseur externe non pris en charge.")

