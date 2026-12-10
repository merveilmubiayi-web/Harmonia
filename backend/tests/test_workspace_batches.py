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
