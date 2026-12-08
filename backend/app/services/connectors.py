"""OAuth 2.0 Authorization Code + PKCE and provider API access for Harmonia."""
import base64
import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, urlencode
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
        "scopes": ["https://www.googleapis.com/auth/drive.readonly"],
        "pkce": True,
    },
    "gmail": {
        "client": ("google_client_id", "google_client_secret"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": ["https://www.googleapis.com/auth/gmail.readonly"],
        "pkce": True,
    },
    "google_calendar": {
        "client": ("google_client_id", "google_client_secret"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scopes": ["https://www.googleapis.com/auth/calendar.events.readonly"],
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
        "scopes": ["channels:read", "search:read", "users:read"],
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
        "scopes": ["read:user", "read:org"],
        "pkce": False,
    },
}

CONNECTORS = (
    {"provider": "google_drive", "name": "Google Drive", "category": "knowledge", "actions": ["search", "read"]},
    {"provider": "gmail", "name": "Gmail", "category": "communication", "actions": ["search", "read"]},
    {"provider": "google_calendar", "name": "Google Calendar", "category": "planning", "actions": ["search", "read"]},
    {"provider": "microsoft_365", "name": "Microsoft 365", "category": "productivity", "actions": ["search", "read"]},
    {"provider": "slack", "name": "Slack", "category": "communication", "actions": ["search", "read"]},
    {"provider": "notion", "name": "Notion", "category": "knowledge", "actions": ["search", "read"]},
    {"provider": "hubspot", "name": "HubSpot", "category": "crm", "actions": ["search", "read"]},
    {"provider": "github", "name": "GitHub", "category": "development", "actions": ["search", "read"]},
)


def list_catalog() -> list[dict[str, Any]]:
    return [dict(item, scopes=OAUTH[item["provider"]]["scopes"]) for item in CONNECTORS]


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
        raise HTTPException(status_code=409, detail="Ce compte est déjà connecté. Révoquez-le avant de le remplacer.")
    if existing:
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
    pending = conn.execute("select id from public.connector_connections where id=%s and status='pending'", (connection_id,)).fetchone()
    if pending is None:
        raise HTTPException(status_code=409, detail="Cette connexion a été annulée")
    verifier = decrypt_token(bytes(row["code_verifier_ciphertext"]), associated_data=str(connection_id).encode()) if row["code_verifier_ciphertext"] else None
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
    granted_scopes: list[str] = []
    for raw_scopes in (payload.get("scope"), payload.get("scopes"), (payload.get("authed_user") or {}).get("scope")):
        if isinstance(raw_scopes, str):
            granted_scopes.extend(raw_scopes.replace(",", " ").split())
        elif isinstance(raw_scopes, list):
            granted_scopes.extend(raw_scopes)
    if not granted_scopes:
        granted_scopes = list(OAUTH[provider]["scopes"])
    granted_scopes = sorted(set(granted_scopes))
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


def _provider_search(provider: str, token: str, query: str) -> list[dict]:
    """Read-only provider tools. Never expose raw access tokens to agents or logs."""
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    q = query.strip()[:300]
    if not q:
        return []
    with httpx.Client(timeout=18, headers=headers) as client:
        if provider == "google_drive":
            safe = q.replace("\\", "\\\\").replace("'", "\\'")
            data = client.get("https://www.googleapis.com/drive/v3/files", params={
                "q": f"trashed = false and (name contains '{safe}' or fullText contains '{safe}')",
                "pageSize": 5, "orderBy": "modifiedTime desc",
                "fields": "files(id,name,mimeType,webViewLink,modifiedTime)",
            }).json()
            return [{"title": x.get("name"), "url": x.get("webViewLink"), "excerpt": x.get("mimeType", "")} for x in data.get("files", [])]
        if provider == "gmail":
            listing = client.get("https://gmail.googleapis.com/gmail/v1/users/me/messages", params={"q": q, "maxResults": 5}).json()
            found = []
            for item in listing.get("messages", [])[:5]:
                detail = client.get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{item['id']}", params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]}).json()
                headers_meta = {h.get("name"): h.get("value") for h in detail.get("payload", {}).get("headers", [])}
                found.append({"title": headers_meta.get("Subject", "E-mail"), "url": f"https://mail.google.com/mail/u/0/#all/{item['id']}", "excerpt": f"{headers_meta.get('From','')} — {detail.get('snippet','')}"[:1200]})
            return found
        if provider == "google_calendar":
            data = client.get("https://www.googleapis.com/calendar/v3/calendars/primary/events", params={"q": q, "maxResults": 5, "orderBy": "startTime", "singleEvents": "true"}).json()
            return [{"title": x.get("summary", "Événement"), "url": x.get("htmlLink"), "excerpt": f"{x.get('start',{}).get('dateTime') or x.get('start',{}).get('date','')} — {x.get('description','')}"[:1200]} for x in data.get("items", [])]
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
            data = client.get("https://api.github.com/search/issues", params={"q": q, "per_page": 5, "sort": "updated"}).json()
            return [{"title": x.get("title"), "url": x.get("html_url"), "excerpt": x.get("body", "")[:1200]} for x in data.get("items", [])]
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


def search_available_sources(conn: Connection, actor: AuthUser, organization_id: UUID, query: str) -> list[dict]:
    """Tool read-only called by ATLAS before delegating a task."""
    if get_active_membership(conn, actor.id, organization_id) is None:
        return []
    rows = conn.execute(
        """select distinct on (provider) id,provider,scope,owner_user_id,granted_scopes
           from public.connector_connections
           where organization_id=%s and status='connected'
             and (scope='organization' or owner_user_id=%s)
           order by provider, case when scope='personal' then 0 else 1 end""",
        (organization_id, actor.id),
    ).fetchall()
    results: list[dict] = []
    for row in rows:
        provider = row["provider"]
        required = {
            "google_drive": "https://www.googleapis.com/auth/drive.readonly",
            "gmail": "https://www.googleapis.com/auth/gmail.readonly",
            "google_calendar": "https://www.googleapis.com/auth/calendar.events.readonly",
            "microsoft_365": "Mail.Read",
            "slack": "search:read",
            "notion": "read_content",
            "hubspot": "crm.objects.contacts.read",
            "github": "read:user",
        }.get(provider)
        if required and required not in (row["granted_scopes"] or []):
            continue
        cred = conn.execute(
            "select access_token_ciphertext,refresh_token_ciphertext,expires_at from public.connector_credentials where connection_id=%s",
            (row["id"],),
        ).fetchone()
        if not cred:
            continue
        try:
            if cred["expires_at"] and cred["expires_at"] <= datetime.now(timezone.utc):
                if not cred["refresh_token_ciphertext"]:
                    continue
                refreshed = _refresh_access_token(conn, row["id"], provider, bytes(cred["refresh_token_ciphertext"]))
                if not refreshed:
                    continue
                token = refreshed[0]
            else:
                token = decrypt_token(bytes(cred["access_token_ciphertext"]), associated_data=str(row["id"]).encode())
            found = _provider_search(provider, token, query)
            for item in found[:5]:
                results.append({"provider": provider, "title": item.get("title"), "url": item.get("url"), "excerpt": item.get("excerpt", "")[:1200]})
        except Exception:
            # Un provider défaillant ne bloque jamais la mission et aucun secret n'est logué.
            continue
    return results[:20]
