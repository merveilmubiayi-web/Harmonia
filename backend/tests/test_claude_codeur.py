import time

import pytest
from fastapi import HTTPException

from app.services import claude_codeur


def test_runtime_proxy_token_round_trip(monkeypatch):
    monkeypatch.setattr(claude_codeur, "_signing_key", lambda: b"test-signing-key")
    token = claude_codeur._encode_token({
        "aud": "harmonia-claude-codeur-proxy",
        "scope": "anthropic:messages",
        "run_id": "run-123",
        "repository": "merveilmubiayi-web/Harmonia",
        "exp": int(time.time()) + 60,
    })

    payload = claude_codeur.verify_proxy_token(token, "run-123")

    assert payload["repository"] == "merveilmubiayi-web/Harmonia"


def test_runtime_proxy_token_rejects_wrong_signature(monkeypatch):
    monkeypatch.setattr(claude_codeur, "_signing_key", lambda: b"test-signing-key")
    token = claude_codeur._encode_token({
        "aud": "harmonia-claude-codeur-proxy",
        "scope": "anthropic:messages",
        "run_id": "run-123",
        "exp": int(time.time()) + 60,
    })
    monkeypatch.setattr(claude_codeur, "_signing_key", lambda: b"different-key")

    with pytest.raises(HTTPException) as exc:
        claude_codeur.verify_proxy_token(token)

    assert exc.value.status_code == 401


def test_runtime_proxy_token_rejects_expired_token(monkeypatch):
    monkeypatch.setattr(claude_codeur, "_signing_key", lambda: b"test-signing-key")
    token = claude_codeur._encode_token({
        "aud": "harmonia-claude-codeur-proxy",
        "scope": "anthropic:messages",
        "run_id": "run-123",
        "exp": int(time.time()) - 1,
    })

    with pytest.raises(HTTPException) as exc:
        claude_codeur.verify_proxy_token(token)

    assert exc.value.status_code == 401


def test_report_rejects_github_workflow_changes(monkeypatch):
    monkeypatch.setattr(claude_codeur.connectors, "_validate_workspace_path", lambda path: None)

    with pytest.raises(HTTPException) as exc:
        claude_codeur._validate_report_files([
            {"path": ".github/workflows/deploy.yml", "content": "name: deploy"}
        ])

    assert exc.value.status_code == 403

def test_report_rejects_dependency_manifests_and_migrations(monkeypatch):
    monkeypatch.setattr(claude_codeur.connectors, "_validate_workspace_path", lambda path: None)

    for path in ("frontend/package.json", "backend/requirements.lock.txt", "supabase/migrations/unsafe.sql"):
        with pytest.raises(HTTPException) as exc:
            claude_codeur._validate_report_files([{"path": path, "content": "protected"}])
        assert exc.value.status_code == 403


def test_report_enforces_file_count_and_size(monkeypatch):
    monkeypatch.setattr(claude_codeur.connectors, "_validate_workspace_path", lambda path: None)

    with pytest.raises(HTTPException) as too_many:
        claude_codeur._validate_report_files([
            {"path": f"src/file-{i}.ts", "content": "x"} for i in range(21)
        ])
    assert too_many.value.status_code == 422

    with pytest.raises(HTTPException) as too_large:
        claude_codeur._validate_report_files([
            {"path": "src/file.ts", "content": "x" * 200_001}
        ])
    assert too_large.value.status_code == 413

def test_repository_resolver_selects_unique_connected_repository(monkeypatch):
    from uuid import uuid4

    repositories = [{
        "full_name": "merveilmubiayi-web/Harmonia",
        "name": "Harmonia",
        "description": "AI team SaaS",
        "default_branch": "main",
        "permissions": {"push": True},
    }]
    monkeypatch.setattr(
        claude_codeur.connectors,
        "_github_workspace_token",
        lambda *args, **kwargs: "github-token",
    )
    monkeypatch.setattr(
        claude_codeur.connectors,
        "_github_api_get",
        lambda token, path, params=None: repositories if path == "/user/repos" else {},
    )

    owner, repo, branch = claude_codeur.resolve_github_repository(
        None, object(), uuid4(), "Modifie le dépôt Harmonia"
    )

    assert (owner, repo, branch) == ("merveilmubiayi-web", "Harmonia", "main")


def test_repository_resolver_rejects_ambiguous_repositories(monkeypatch):
    from uuid import uuid4

    repositories = [
        {"full_name": "org/Harmonia", "name": "Harmonia"},
        {"full_name": "org/Harmonia-legacy", "name": "Harmonia-legacy"},
    ]
    monkeypatch.setattr(
        claude_codeur.connectors,
        "_github_workspace_token",
        lambda *args, **kwargs: "github-token",
    )
    monkeypatch.setattr(
        claude_codeur.connectors,
        "_github_api_get",
        lambda token, path, params=None: repositories,
    )

    with pytest.raises(HTTPException) as exc:
        claude_codeur.resolve_github_repository(None, object(), uuid4(), "Modifie le dépôt")

    assert exc.value.status_code == 409
