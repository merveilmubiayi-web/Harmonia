from fastapi import HTTPException
import pytest

from app.services.workspace import suggest_file_update


class FakeCodeLLM:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def complete_json(self, *, system, user):
        self.calls.append((system, user))
        return self.payload


def test_atlas_proposes_complete_updated_file_without_claiming_execution():
    llm = FakeCodeLLM({
        "summary": "Ajoute une validation d'entrée.",
        "updated_content": "def validate(value):\n    return bool(value)\n",
        "changes": ["Ajoute une validation."],
        "tests": ["pytest -q"],
        "risks": [],
    })

    result = suggest_file_update(
        llm,
        path="backend/app/example.py",
        objective="Ajouter une validation d'entrée.",
        current_content="def validate(value):\n    return True\n",
    )

    assert result["updated_content"].startswith("def validate")
    assert result["tests"] == ["pytest -q"]
    assert "proposes seulement" in llm.calls[0][0]
    assert "backend/app/example.py" in llm.calls[0][1]


def test_atlas_suggestion_fails_honestly_when_existing_model_is_missing():
    with pytest.raises(HTTPException) as error:
        suggest_file_update(None, path="README.md", objective="Améliorer la documentation.", current_content="")

    assert error.value.status_code == 503
    assert "service supplémentaire" in error.value.detail


def test_atlas_rejects_unstructured_code_proposal():
    llm = FakeCodeLLM({"summary": "Réponse incomplète"})
    with pytest.raises(HTTPException) as error:
        suggest_file_update(
            llm, path="README.md", objective="Améliorer la documentation.", current_content="# Harmonia"
        )
    assert error.value.status_code == 502


def test_atlas_rejects_oversized_updated_file():
    llm = FakeCodeLLM({
        "summary": "Fichier généré.",
        "updated_content": "x" * 200_001,
        "changes": [],
        "tests": [],
        "risks": [],
    })
    with pytest.raises(HTTPException) as error:
        suggest_file_update(
            llm, path="README.md", objective="Générer un fichier trop volumineux.", current_content=""
        )
    assert error.value.status_code == 413
