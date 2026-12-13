"""Tests unitaires de la préparation de lots Codeur."""
import pytest
from fastapi import HTTPException

from app.services import workspace_batches


class ProposalLLM:
    def complete_json(self, *, system: str, user: str):
        return {
            "summary": "Correction cohérente sur plusieurs fichiers.",
            "files": [
                {"path": "frontend/a.ts", "content": "export const a = 2;", "summary": "Met à jour A"},
                {"path": "frontend/b.ts", "content": "export const b = 3;", "summary": "Met à jour B"},
            ],
            "changes": ["Synchronise les deux modules."],
            "tests": ["npm run build"],
            "risks": [],
        }


def test_propose_batch_preserves_source_shas_and_returns_complete_files():
    result = workspace_batches.propose_batch(
        ProposalLLM(),
        objective="Corriger les deux modules de façon cohérente.",
        files=[
            {"path": "frontend/a.ts", "sha": "sha-a", "content": "export const a = 1;"},
            {"path": "frontend/b.ts", "sha": "sha-b", "content": "export const b = 1;"},
        ],
    )
    assert [item["path"] for item in result["files"]] == ["frontend/a.ts", "frontend/b.ts"]
    assert [item["expected_sha"] for item in result["files"]] == ["sha-a", "sha-b"]
    assert result["files"][0]["content"] == "export const a = 2;"


def test_propose_batch_rejects_paths_outside_repository():
    with pytest.raises(HTTPException) as error:
        workspace_batches.propose_batch(
            ProposalLLM(),
            objective="Corriger le code en toute sécurité.",
            files=[{"path": "../secrets.txt", "sha": "sha-a", "content": "secret"}],
        )
    assert error.value.status_code in (403, 422)


def test_propose_batch_rejects_more_than_twenty_files():
    with pytest.raises(HTTPException) as error:
        workspace_batches.propose_batch(
            ProposalLLM(),
            objective="Corriger les modules du dépôt.",
            files=[{"path": f"src/file{i}.ts", "sha": "sha", "content": "x"} for i in range(21)],
        )
    assert error.value.status_code == 422


class FakeCursor:
    rowcount = 1


class FakeConnection:
    def __init__(self):
        self.statements = []
        self.commits = 0

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        return FakeCursor()

    def commit(self):
        self.commits += 1


def _draft(status="success", base_sha="base123"):
    return {
        "id": "draft-1",
        "repository_owner": "owner",
        "repository_name": "repo",
        "base_branch": "main",
        "base_sha": base_sha,
        "validation_status": status,
        "committed_sha": None,
        "files": [
            {"path": "src/a.py", "expected_sha": "blob-a", "content": "a = 2"},
            {"path": "src/b.py", "expected_sha": "blob-b", "content": "b = 2"},
        ],
    }


def test_commit_draft_creates_one_atomic_commit_for_all_files(monkeypatch):
    actor = type("Actor", (), {"id": "user-1"})()
    conn = FakeConnection()
    calls = []

    monkeypatch.setattr(workspace_batches, "_owned_draft", lambda *args: _draft())
    monkeypatch.setattr(workspace_batches.connectors, "_github_workspace_token", lambda *args: "token")
    monkeypatch.setattr(workspace_batches, "record_event", lambda *args: None)

    def fake_github(token, method, path, payload=None):
        calls.append((method, path, payload))
        if method == "GET" and path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "base123"}}
        if method == "GET" and "/contents/src/a.py" in path:
            return {"sha": "blob-a"}
        if method == "GET" and "/contents/src/b.py" in path:
            return {"sha": "blob-b"}
        if method == "POST" and path.endswith("/git/blobs"):
            return {"sha": f"new-blob-{len([x for x in calls if x[1].endswith('/git/blobs')])}"}
        if method == "GET" and path.endswith("/git/commits/base123"):
            return {"tree": {"sha": "tree-base"}}
        if method == "POST" and path.endswith("/git/trees"):
            assert len(payload["tree"]) == 2
            return {"sha": "tree-new"}
        if method == "POST" and path.endswith("/git/commits"):
            assert payload["parents"] == ["base123"]
            return {"sha": "commit-new", "html_url": "https://github.com/owner/repo/commit/commit-new"}
        if method == "POST" and path.endswith("/git/refs"):
            assert payload["ref"].startswith("refs/heads/codeur/")
            assert payload["sha"] == "commit-new"
            return {}
        if method == "POST" and path.endswith("/pulls"):
            assert payload["base"] == "main"
            assert payload["head"].startswith("codeur/")
            return {"html_url": "https://github.com/owner/repo/pull/42"}
        raise AssertionError(f"Unexpected GitHub call: {method} {path}")

    monkeypatch.setattr(workspace_batches, "_github", fake_github)
    result = workspace_batches.commit_draft(conn, actor, "org-1", "draft-1", True, "Batch update")

    assert result["commit_sha"] == "commit-new"
    assert result["file_count"] == 2
    assert result["branch"].startswith("codeur/")
    assert result["pull_request_url"] == "https://github.com/owner/repo/pull/42"
    assert len([call for call in calls if call[0] == "PATCH"]) == 0
    assert len([call for call in calls if call[0] == "POST" and call[1].endswith("/git/refs")]) == 1
    assert len([call for call in calls if call[0] == "POST" and call[1].endswith("/pulls")]) == 1
    assert conn.commits == 2


def test_commit_draft_refuses_to_deliver_when_validation_failed(monkeypatch):
    actor = type("Actor", (), {"id": "user-1"})()
    monkeypatch.setattr(workspace_batches, "_owned_draft", lambda *args: _draft(status="failure"))
    with pytest.raises(HTTPException) as error:
        workspace_batches.commit_draft(FakeConnection(), actor, "org-1", "draft-1", True, "Batch update")
    assert error.value.status_code == 409


def test_commit_draft_refuses_stale_branch_before_creating_blobs(monkeypatch):
    actor = type("Actor", (), {"id": "user-1"})()
    calls = []
    monkeypatch.setattr(workspace_batches, "_owned_draft", lambda *args: _draft())
    monkeypatch.setattr(workspace_batches.connectors, "_github_workspace_token", lambda *args: "token")

    def fake_github(token, method, path, payload=None):
        calls.append((method, path))
        return {"object": {"sha": "newer-commit"}}

    monkeypatch.setattr(workspace_batches, "_github", fake_github)
    with pytest.raises(HTTPException) as error:
        workspace_batches.commit_draft(FakeConnection(), actor, "org-1", "draft-1", True, "Batch update")
    assert error.value.status_code == 409
    assert len(calls) == 1
