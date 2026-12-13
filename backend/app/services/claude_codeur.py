"""Secure GitHub Actions execution bridge for the external Claude Codeur agent."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb

from app.audit import record_event
from app.auth import AuthUser
from app.config import get_settings
from app.services import connectors
from app.services import workspace_batches

logger = logging.getLogger(__name__)

GITHUB_ACTIONS_ISSUER = "https://token.actions.githubusercontent.com"
GITHUB_ACTIONS_AUDIENCE = "harmonia-claude-codeur"
GITHUB_REPOSITORY = "merveilmubiayi-web/Harmonia"
GITHUB_WORKFLOW_REF = (
    "merveilmubiayi-web/Harmonia/.github/workflows/claude-codeur.yml@refs/heads/main"
)
MAX_REPORT_FILES = 20
MAX_REPORT_BYTES = 600_000
MAX_PROXY_BODY_BYTES = 10_000_000
MAX_PROXY_OUTPUT_TOKENS = 16_384
MAX_PROXY_REQUESTS = 150
MAX_PROXY_INPUT_BYTES = 80_000_000
MAX_PROXY_TOTAL_OUTPUT_TOKENS = 500_000


@lru_cache(maxsize=1)
def _github_actions_jwks():
    from jwt import PyJWKClient
    return PyJWKClient(f"{GITHUB_ACTIONS_ISSUER}/.well-known/jwks")


def _verify_workflow_token(token: str) -> dict:
    try:
        import jwt

        signing_key = _github_actions_jwks().get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=GITHUB_ACTIONS_AUDIENCE,
            issuer=GITHUB_ACTIONS_ISSUER,
            options={"require": ["exp", "iat", "nbf", "sub", "run_id", "repository"]},
        )
    except Exception as exc:
        logger.warning("Claude Codeur OIDC authentication rejected (%s)", type(exc).__name__)
        raise HTTPException(status_code=401, detail="Jeton GitHub Actions invalide ou expiré.") from None

    if (
        claims.get("repository") != GITHUB_REPOSITORY
        or claims.get("ref") != "refs/heads/main"
        or claims.get("workflow_ref") != GITHUB_WORKFLOW_REF
        or claims.get("event_name") != "workflow_dispatch"
    ):
        raise HTTPException(status_code=403, detail="Ce workflow GitHub n'est pas autorisé.")
    return claims


def _nonce_hash(nonce: str) -> str:
    return hashlib.sha256(nonce.encode("utf-8")).hexdigest()


def _signing_key() -> bytes:
    secret = get_settings().connector_encryption_key
    if not secret:
        raise HTTPException(status_code=503, detail="La clé serveur de signature Claude Codeur n'est pas configurée.")
    return hashlib.sha256(("harmonia-claude-codeur-v1:" + secret).encode("utf-8")).digest()


def _encode_token(payload: dict) -> str:
    body = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).decode("ascii").rstrip("=")
    signature = hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest()
    sig = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return body + "." + sig


def _decode_token(token: str) -> dict:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest()
        supplied = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if not hmac.compare_digest(expected, supplied):
            raise ValueError("signature")
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if (
            payload.get("aud") != "harmonia-claude-codeur-proxy"
            or int(payload.get("exp", 0)) <= int(time.time())
            or payload.get("scope") != "anthropic:messages"
        ):
            raise ValueError("claims")
        return payload
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Jeton de session Claude Codeur invalide ou expiré.") from None


def _validate_repo_and_branch(owner: str, repo: str, branch: str) -> None:
    connectors._validate_github_repo(owner, repo)
    if (
        not branch or len(branch) > 120 or branch.startswith("/")
        or branch.endswith("/") or ".." in branch
        or not re.fullmatch(r"[A-Za-z0-9._/-]+", branch)
    ):
        raise HTTPException(status_code=422, detail="Branche GitHub invalide.")


def resolve_github_repository(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    query: str,
) -> tuple[str, str, str]:
    token = connectors._github_workspace_token(
        conn, actor, organization_id, require_workflow_scope=True
    )
    github_url = re.search(
        r"https?://github\.com/([A-Za-z0-9_.-]{1,39})/([A-Za-z0-9_.-]{1,100})",
        query or "",
        re.IGNORECASE,
    )
    repository = None
    if github_url:
        owner, repo_name = github_url.group(1), github_url.group(2).removesuffix(".git")
        connectors._validate_github_repo(owner, repo_name)
        repository = connectors._github_api_get(token, f"/repos/{owner}/{repo_name}")
    else:
        repositories = connectors._github_api_get(token, "/user/repos", {
            "sort": "updated",
            "direction": "desc",
            "per_page": 100,
            "affiliation": "owner,collaborator,organization_member",
        })
        if not isinstance(repositories, list) or not repositories:
            raise HTTPException(status_code=404, detail="Aucun dépôt GitHub accessible n'est connecté à Harmonia.")
        explicit_matches = []
        for owner, repo_name in re.findall(r"\b([A-Za-z0-9_.-]{1,39})/([A-Za-z0-9_.-]{1,100})\b", query or ""):
            full_name = f"{owner}/{repo_name}".casefold()
            match = next((item for item in repositories if str(item.get("full_name") or "").casefold() == full_name), None)
            if match:
                explicit_matches.append(match)
        if explicit_matches:
            repository = explicit_matches[0]
        else:
            stop_words = {
                "modifie", "modifier", "corrige", "corriger", "developpe", "developper",
                "depot", "repository", "repo", "github", "dans", "sur", "mon", "ma",
                "le", "la", "les", "pour", "avec", "application", "site", "code",
            }
            query_tokens = {
                word for word in re.findall(r"[a-z0-9_-]{3,}", (query or "").casefold())
                if word not in stop_words
            }
            ranked = []
            for item in repositories:
                if not isinstance(item, dict) or not item.get("full_name"):
                    continue
                full_name = str(item.get("full_name") or "").casefold()
                repo_name = str(item.get("name") or "").casefold()
                description = str(item.get("description") or "").casefold()
                searchable = full_name + " " + repo_name + " " + description
                score = sum(
                    3 if word in repo_name else 2 if word in full_name else 1
                    for word in query_tokens if word in searchable
                )
                if score:
                    ranked.append((score, item))
            ranked.sort(key=lambda item: (-item[0], str(item[1].get("full_name") or "")))
            if ranked and (len(ranked) == 1 or ranked[0][0] > ranked[1][0]):
                repository = ranked[0][1]
            elif len(repositories) == 1:
                repository = repositories[0]
            else:
                raise HTTPException(
                    status_code=409,
                    detail="Plusieurs dépôts GitHub sont accessibles. Précise le dépôt au format propriétaire/nom, par exemple organisation/projet.",
                )
    if not isinstance(repository, dict) or not repository.get("full_name"):
        raise HTTPException(status_code=404, detail="Le dépôt GitHub demandé n'est pas accessible.")
    if repository.get("archived"):
        raise HTTPException(status_code=409, detail="Ce dépôt GitHub est archivé.")
    permissions = repository.get("permissions") or {}
    if permissions.get("push") is False:
        raise HTTPException(status_code=403, detail="La connexion GitHub n'a pas le droit d'écriture sur ce dépôt.")
    owner, separator, repo_name = str(repository["full_name"]).partition("/")
    if not separator:
        raise HTTPException(status_code=422, detail="Nom de dépôt GitHub invalide.")
    _validate_repo_and_branch(owner, repo_name, str(repository.get("default_branch") or "main"))
    return owner, repo_name, str(repository.get("default_branch") or "main")


def start_run(
    conn: Connection,
    actor: AuthUser,
    organization_id: UUID,
    owner: str,
    repo: str,
    base_branch: str | None,
    objective: str,
    *,
    mission_id: UUID | None = None,
    task_id: UUID | None = None,
) -> dict:
    if bool(mission_id) != bool(task_id):
        raise HTTPException(status_code=422, detail="La mission et la tâche doivent être fournies ensemble.")
    objective = (objective or "").strip()
    if len(objective) < 10 or len(objective) > 8000:
        raise HTTPException(status_code=422, detail="La mission Claude Codeur doit contenir entre 10 et 8 000 caractères.")

    token = connectors._github_workspace_token(
        conn, actor, organization_id, require_workflow_scope=True
    )
    repository = workspace_batches._github(token, "GET", f"/repos/{owner}/{repo}")
    if repository.get("archived"):
        raise HTTPException(status_code=409, detail="Ce dépôt GitHub est archivé.")
    if (repository.get("permissions") or {}).get("push") is False:
        raise HTTPException(status_code=403, detail="La connexion GitHub n'a pas le droit d'écriture sur ce dépôt.")
    base_branch = base_branch or str(repository.get("default_branch") or "main")
    _validate_repo_and_branch(owner, repo, base_branch)
    head = workspace_batches._github(
        token, "GET", f"/repos/{owner}/{repo}/git/ref/heads/{base_branch.replace('/', '%2F')}"
    )
    base_sha = (head.get("object") or {}).get("sha")
    if not isinstance(base_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", base_sha):
        raise HTTPException(status_code=502, detail="Impossible de confirmer le commit source du dépôt.")

    run_id = uuid4()
    nonce = secrets.token_urlsafe(32)
    work_branch = f"claude-codeur/{run_id.hex[:12]}"
    conn.execute(
        """insert into public.claude_codeur_runs
           (id,organization_id,created_by,repository_owner,repository_name,
            base_branch,base_sha,work_branch,objective,nonce_hash,mission_id,task_id)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            run_id, organization_id, actor.id, owner, repo, base_branch,
            base_sha, work_branch, objective, _nonce_hash(nonce), mission_id, task_id,
        ),
    )
    conn.commit()

    try:
        workspace_batches._github(
            token,
            "POST",
            f"/repos/{GITHUB_REPOSITORY}/actions/workflows/claude-codeur.yml/dispatches",
            {
                "ref": "main",
                "inputs": {
                    "run_id": str(run_id),
                    "nonce": nonce,
                    "target_owner": owner,
                    "target_repo": repo,
                    "base_branch": base_branch,
                    "base_sha": base_sha,
                    "work_branch": work_branch,
                    "objective": objective,
                },
            },
        )
    except Exception:
        conn.execute(
            "update public.claude_codeur_runs set status='failure', summary=%s, updated_at=now() where id=%s",
            ("GitHub n'a pas accepté le lancement du runner Claude Codeur.", run_id),
        )
        conn.commit()
        raise

    record_event(conn, organization_id, actor.id, "workspace.claude_codeur_dispatched", {
        "run_id": str(run_id),
        "repository": f"{owner}/{repo}",
        "branch": work_branch,
        "base_sha": base_sha,
    })
    conn.commit()
    return {
        "run_id": str(run_id),
        "status": "queued",
        "repository": f"{owner}/{repo}",
        "base_branch": base_branch,
        "work_branch": work_branch,
        "base_sha": base_sha,
        "message": "Claude Codeur a été lancé dans un runner GitHub temporaire. Aucune modification n'est écrite sur main.",
    }


def issue_runtime_session(
    conn: Connection,
    oidc_token: str,
    run_id: UUID,
    nonce: str,
    *,
    target_owner: str,
    target_repo: str,
    base_branch: str,
    base_sha: str,
    work_branch: str,
    objective: str,
) -> dict:
    claims = _verify_workflow_token(oidc_token)
    row = conn.execute(
        """select id,organization_id,created_by,repository_owner,repository_name,
                  base_branch,base_sha,work_branch,objective,nonce_hash,status,expires_at
           from public.claude_codeur_runs where id=%s for update""",
        (run_id,),
    ).fetchone()
    if row is None or not hmac.compare_digest(row["nonce_hash"], _nonce_hash(nonce)):
        raise HTTPException(status_code=404, detail="Session Claude Codeur introuvable.")
    if (
        row["repository_owner"] != target_owner
        or row["repository_name"] != target_repo
        or row["base_branch"] != base_branch
        or row["base_sha"] != base_sha
        or row["work_branch"] != work_branch
        or row["objective"] != objective
    ):
        raise HTTPException(status_code=403, detail="Les paramètres du runner ne correspondent pas à la mission enregistrée.")
    if row["status"] not in {"queued", "running"} or row["expires_at"] <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Cette mission Claude Codeur a expiré ou est déjà terminée.")
    github_run_id = int(claims["run_id"])
    conn.execute(
        """update public.claude_codeur_runs
           set status='running',github_run_id=%s,updated_at=now() where id=%s""",
        (github_run_id, run_id),
    )
    checkout_token = connectors._github_workspace_token(
        conn,
        AuthUser(id=row["created_by"], email=None),
        row["organization_id"],
        require_workflow_scope=True,
    )
    conn.commit()
    runtime_token = _encode_token({
        "aud": "harmonia-claude-codeur-proxy",
        "scope": "anthropic:messages",
        "run_id": str(run_id),
        "github_run_id": github_run_id,
        "repository": f"{row['repository_owner']}/{row['repository_name']}",
        "branch": row["work_branch"],
        "exp": int(time.time()) + 45 * 60,
    })
    return {
        "token": runtime_token,
        "checkout_token": checkout_token,
        "expires_in": 2700,
    }


def _validate_report_files(files: Any) -> list[dict]:
    if not isinstance(files, list) or len(files) > MAX_REPORT_FILES:
        raise HTTPException(status_code=422, detail="Inventaire de fichiers Claude Codeur invalide.")
    normalized = []
    seen_paths = set()
    total = 0
    protected_names = {
        "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
        "pyproject.toml", "requirements.txt", "requirements.lock.txt",
        "pipfile", "pipfile.lock", "uv.lock", "poetry.lock", ".npmrc", ".pypirc",
    }
    for item in files:
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Fichier de rapport invalide.")
        path = str(item.get("path") or "")
        connectors._validate_workspace_path(path)
        normalized_path = path.replace("\\", "/").strip("/")
        lower_path = normalized_path.casefold()
        name = lower_path.rsplit("/", 1)[-1]
        if (
            lower_path.startswith(".github/workflows/")
            or lower_path.startswith("supabase/migrations/")
            or name in protected_names
            or name.startswith(".env")
            or name.endswith((".pem", ".key", ".p12", ".pfx", ".secret", ".token"))
        ):
            raise HTTPException(status_code=403, detail="Claude Codeur ne peut pas modifier les fichiers protégés.")
        if normalized_path in seen_paths:
            raise HTTPException(status_code=422, detail="Un fichier apparaît plusieurs fois dans le rapport.")
        seen_paths.add(normalized_path)
        content = item.get("content")
        if not isinstance(content, str) or len(content.encode("utf-8")) > 200_000:
            raise HTTPException(status_code=413, detail="Un fichier généré dépasse la limite autorisée.")
        total += len(content.encode("utf-8"))
        if total > MAX_REPORT_BYTES:
            raise HTTPException(status_code=413, detail="Le rapport de code dépasse 600 Ko.")
        normalized.append({
            "path": path,
            "content": content,
            "summary": str(item.get("summary") or "")[:2000],
        })
    return normalized


def report_run(conn: Connection, oidc_token: str, payload: dict) -> dict:
    claims = _verify_workflow_token(oidc_token)
    try:
        run_id = UUID(str(payload.get("run_id")))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Identifiant de mission invalide.") from None
    nonce = payload.get("nonce")
    if not isinstance(nonce, str) or len(nonce) < 32:
        raise HTTPException(status_code=422, detail="Nonce de mission invalide.")

    row = conn.execute(
        """select id,organization_id,created_by,repository_owner,repository_name,objective,
                  mission_id,task_id,nonce_hash,status,github_run_id,expires_at
           from public.claude_codeur_runs where id=%s for update""",
        (run_id,),
    ).fetchone()
    if row is None or not hmac.compare_digest(row["nonce_hash"], _nonce_hash(nonce)):
        raise HTTPException(status_code=404, detail="Mission Claude Codeur introuvable.")
    if row["status"] not in {"queued", "running"}:
        raise HTTPException(status_code=409, detail="Cette mission Claude Codeur a déjà été clôturée.")
    if row["expires_at"] <= datetime.now(timezone.utc):
        raise HTTPException(status_code=410, detail="Le délai de cette exécution Claude Codeur est expiré.")
    if (
        int(claims["run_id"]) <= 0
        or (
            row["github_run_id"] is not None
            and int(claims["run_id"]) != int(row["github_run_id"])
        )
        or (row["github_run_id"] is None and row["status"] != "queued")
    ):
        raise HTTPException(status_code=403, detail="Cette exécution GitHub Actions ne correspond pas à la mission.")

    status = payload.get("status")
    if status not in {"success", "failure"}:
        raise HTTPException(status_code=422, detail="Statut final Claude Codeur invalide.")
    files = _validate_report_files(payload.get("files", []))
    tests = payload.get("tests_run") if isinstance(payload.get("tests_run"), list) else []
    blockers = payload.get("blockers") if isinstance(payload.get("blockers"), list) else []
    next_steps = payload.get("next_steps") if isinstance(payload.get("next_steps"), list) else []
    if len(tests) > 40 or len(blockers) > 20 or len(next_steps) > 20:
        raise HTTPException(status_code=422, detail="Le rapport Claude Codeur contient trop d'éléments.")
    summary = str(payload.get("summary") or "")[:4000]
    pr_url = str(payload.get("pull_request_url") or "")[:1000] or None
    if pr_url and not re.fullmatch(
        rf"https://github\.com/{re.escape(row['repository_owner'])}/{re.escape(row['repository_name'])}/pull/[0-9]+",
        pr_url,
    ):
        raise HTTPException(status_code=422, detail="Lien de pull request non autorisé.")
    if status == "success" and not pr_url:
        raise HTTPException(status_code=422, detail="Une exécution réussie doit fournir sa pull request.")
    if status == "success" and row["github_run_id"] is None:
        raise HTTPException(status_code=403, detail="Une exécution sans session Claude authentifiée ne peut pas être déclarée réussie.")
    report = {
        "summary": summary,
        "files": files,
        "tests_run": tests,
        "blockers": blockers,
        "next_steps": next_steps,
    }
    conn.execute(
        """update public.claude_codeur_runs
           set status=%s,pull_request_url=%s,summary=%s,files_changed=%s,
               tests_run=%s,blockers=%s,next_steps=%s,report=%s,updated_at=now()
           where id=%s""",
        (
            status, pr_url, summary, Jsonb([{"path": f["path"], "summary": f["summary"]} for f in files]),
            Jsonb(tests), Jsonb(blockers), Jsonb(next_steps), Jsonb(report), run_id,
        ),
    )
    mission_id = row["mission_id"]
    task_id = row["task_id"]
    if mission_id and task_id:
        from app.services import missions as mission_db

        task = conn.execute(
            "select status from public.tasks where id=%s and mission_id=%s",
            (task_id, mission_id),
        ).fetchone()
        if task and task["status"] == "running":
            task_status = "completed" if status == "success" else "failed"
            if status == "success":
                code_bundle = {
                    "project_name": row["repository_name"],
                    "summary": summary or "Modifications réalisées par Claude Codeur.",
                    "files": files,
                    "risks": blockers,
                }
                task_output = {
                    "summary": summary or "Claude Codeur a terminé les modifications.",
                    "findings": [
                        f"{len(files)} fichier(s) modifié(s) dans {row['repository_owner']}/{row['repository_name']}.",
                        f"Pull request : {pr_url}",
                        *[str(item)[:1000] for item in tests],
                    ],
                    "risks": [str(item)[:1000] for item in blockers],
                    "code_bundle": code_bundle,
                    "pull_request_url": pr_url,
                    "tests_run": tests,
                    "external_run_id": str(run_id),
                }
            else:
                task_output = {
                    "category": "external_agent_failed",
                    "message": summary or "Claude Codeur n'a pas terminé la mission.",
                    "findings": [str(item)[:1000] for item in tests],
                    "risks": [str(item)[:1000] for item in blockers],
                    "next_steps": [str(item)[:1000] for item in next_steps],
                    "external_run_id": str(run_id),
                }
            mission_db.set_task_state(conn, task_id=task_id, status=task_status, output=task_output)
            mission_db.append_task_activity(conn, task_id, {
                "kind": "claude_codeur_completed" if status == "success" else "claude_codeur_failed",
                "message": summary or ("Claude Codeur a terminé et créé une pull request." if status == "success" else "L'exécution Claude Codeur a échoué."),
                "at": datetime.now(timezone.utc).isoformat(),
                "pull_request_url": pr_url,
            })
    conn.commit()
    return {
        "run_id": str(run_id),
        "status": status,
        "pull_request_url": pr_url,
        "mission_id": str(mission_id) if mission_id else None,
        "organization_id": str(row["organization_id"]) if mission_id else None,
        "actor_id": str(row["created_by"]) if mission_id else None,
    }


def get_run(conn: Connection, actor: AuthUser, organization_id: UUID, run_id: UUID) -> dict:
    row = conn.execute(
        """select id,repository_owner,repository_name,base_branch,base_sha,work_branch,
                  status,pull_request_url,summary,files_changed,tests_run,blockers,next_steps,
                  report,created_at,updated_at,expires_at
           from public.claude_codeur_runs
           where id=%s and organization_id=%s and created_by=%s""",
        (run_id, organization_id, actor.id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mission Claude Codeur introuvable.")
    if row["status"] in {"queued", "running"} and row["expires_at"] <= datetime.now(timezone.utc):
        conn.execute(
            """update public.claude_codeur_runs
               set status='failure',
                   summary=coalesce(summary, 'Le runner Claude Codeur a dépassé son délai maximal.'),
                   blockers=case when jsonb_array_length(blockers)=0
                     then '["Le runner isolé a expiré sans rapport final."]'::jsonb else blockers end,
                   updated_at=now()
               where id=%s and status in ('queued','running')""",
            (run_id,),
        )
        conn.commit()
        row = conn.execute(
            """select id,repository_owner,repository_name,base_branch,base_sha,work_branch,
                      status,pull_request_url,summary,files_changed,tests_run,blockers,next_steps,
                      report,created_at,updated_at,expires_at
               from public.claude_codeur_runs
               where id=%s and organization_id=%s and created_by=%s""",
            (run_id, organization_id, actor.id),
        ).fetchone()
    return {**dict(row), "id": str(row["id"])}


def verify_proxy_token(token: str, expected_run_id: str | None = None) -> dict:
    payload = _decode_token(token)
    if expected_run_id and payload.get("run_id") != expected_run_id:
        raise HTTPException(status_code=403, detail="Jeton Claude Codeur limité à une autre mission.")
    return payload


async def proxy_anthropic_request(
    *,
    conn: Connection,
    path: str,
    authorization: str | None,
    body: bytes,
    headers: dict[str, str],
):
    from fastapi.responses import Response, StreamingResponse

    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentification Claude Codeur requise.")
    runtime = _decode_token(token)
    normalized_path = path.strip("/")
    if normalized_path not in {"v1/messages", "v1/messages/count_tokens", "v1/models"}:
        raise HTTPException(status_code=404, detail="Route Anthropic non autorisée.")
    if len(body) > MAX_PROXY_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Requête Claude Codeur trop volumineuse.")
    settings = get_settings()
    if not settings.anthropic_api_key:
        raise HTTPException(status_code=503, detail="La clé Anthropic n'est pas configurée sur le serveur.")
    output_tokens = 0
    if normalized_path == "v1/messages":
        try:
            request_data = json.loads(body or b"{}")
            output_tokens = int(request_data.get("max_tokens", 0))
        except Exception:
            raise HTTPException(status_code=400, detail="Requête Anthropic invalide.") from None
        if output_tokens < 1 or output_tokens > MAX_PROXY_OUTPUT_TOKENS:
            raise HTTPException(status_code=422, detail="Le budget de sortie de Claude Codeur dépasse la limite autorisée.")

    consumed = conn.execute(
        """update public.claude_codeur_runs
           set proxy_requests=proxy_requests+1,
               proxy_input_bytes=proxy_input_bytes+%s,
               proxy_output_tokens=proxy_output_tokens+%s,
               updated_at=now()
           where id=%s and status='running' and expires_at > now()
             and proxy_requests < %s
             and proxy_input_bytes + %s <= %s
             and proxy_output_tokens + %s <= %s
           returning id""",
        (
            len(body), output_tokens, runtime["run_id"],
            MAX_PROXY_REQUESTS, len(body), MAX_PROXY_INPUT_BYTES,
            output_tokens, MAX_PROXY_TOTAL_OUTPUT_TOKENS,
        ),
    ).fetchone()
    if consumed is None:
        raise HTTPException(status_code=429, detail="Le budget ou la durée d'exécution de Claude Codeur est épuisé.")
    conn.commit()

    forwarded = {
        "x-api-key": settings.anthropic_api_key,
        "anthropic-version": headers.get("anthropic-version", "2023-06-01"),
        "content-type": "application/json",
        "accept": headers.get("accept", "application/json"),
    }
    if headers.get("anthropic-beta"):
        forwarded["anthropic-beta"] = headers["anthropic-beta"]
    client = httpx.AsyncClient(timeout=httpx.Timeout(900.0, connect=15.0))
    try:
        upstream_request = client.build_request(
            "POST" if normalized_path != "v1/models" else "GET",
            f"https://api.anthropic.com/{normalized_path}",
            content=body if normalized_path != "v1/models" else None,
            headers=forwarded,
        )
        upstream = await client.send(upstream_request, stream=True)
    except httpx.HTTPError:
        await client.aclose()
        raise HTTPException(status_code=502, detail="Le service Anthropic est momentanément inaccessible.") from None

    response_headers = {}
    for key in ("content-type", "cache-control", "request-id", "anthropic-organization-id"):
        if key in upstream.headers:
            response_headers[key] = upstream.headers[key]
    if "text/event-stream" in upstream.headers.get("content-type", ""):
        async def stream_body():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()
                await client.aclose()
        return StreamingResponse(
            stream_body(), status_code=upstream.status_code,
            headers=response_headers, media_type=None,
        )

    response_body = await upstream.aread()
    status_code = upstream.status_code
    await upstream.aclose()
    await client.aclose()
    return Response(content=response_body, status_code=status_code, headers=response_headers)
