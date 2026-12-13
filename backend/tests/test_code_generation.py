import pytest
from pydantic import ValidationError

from app.agents.code_generation import CodeProjectProposal, generate_code_project


class FakeCodeLLM:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def complete_json(self, *, system, user):
        self.calls.append((system, user))
        return self.payload


def test_codeur_generates_a_complete_multi_file_project_bundle():
    llm = FakeCodeLLM({
        "project_name": "site-vitrine",
        "summary": "Site vitrine responsive avec accueil et styles.",
        "files": [
            {"path": "index.html", "content": "<!doctype html><html><body><main>Accueil</main></body></html>"},
            {"path": "styles.css", "content": "body { font-family: sans-serif; }"},
        ],
        "commands": ["Ouvrir index.html dans un navigateur"],
        "tests": ["Vérifier les liens et l'affichage mobile"],
        "risks": ["Aucun test navigateur exécuté."],
    })

    result = generate_code_project(llm, objective="Crée un site vitrine")

    assert [item["path"] for item in result["files"]] == ["index.html", "styles.css"]
    assert "chaque fichier essentiel" in llm.calls[0][0]
    assert "Crée un site vitrine" in llm.calls[0][1]
    assert "Aucun test navigateur exécuté." in result["risks"]


@pytest.mark.parametrize("path", [
    "../outside.py",
    "/etc/passwd",
    ".env",
    ".env.production",
    "src/.env.local",
    ".env.example",
    "certificates/signing.pem",
    "secrets/private.json",
    "keys/id_rsa",
    "node_modules/pkg/index.js",
])
def test_codeur_rejects_unsafe_generated_paths(path):
    with pytest.raises(ValidationError):
        CodeProjectProposal(
            project_name="demo",
            summary="Projet",
            files=[{"path": path, "content": "do not write"}],
        )


def test_codeur_rejects_duplicate_paths_and_oversized_project():
    with pytest.raises(ValidationError):
        CodeProjectProposal(
            project_name="demo",
            summary="Projet",
            files=[
                {"path": "src/App.tsx", "content": "export default 1"},
                {"path": "src/app.tsx", "content": "export default 2"},
            ],
        )

    with pytest.raises(ValidationError):
        CodeProjectProposal(
            project_name="demo",
            summary="Projet",
            files=[
                {"path": f"large-{index}.txt", "content": "x" * 160_001}
                for index in range(4)
            ],
        )


def test_codeur_retries_once_when_model_returns_invalid_project_schema():
    valid = {
        "project_name": "site-demo",
        "summary": "Site vitrine prêt à ouvrir dans un navigateur.",
        "files": [
            {"path": "index.html", "content": "<main>Bonjour</main>"},
            {"path": "styles.css", "content": "main { max-width: 70rem; }"},
        ],
    }

    class RepairableLLM:
        def __init__(self):
            self.calls = []

        def complete_json(self, *, system, user):
            self.calls.append(system)
            return {"project_name": "site-demo", "summary": "Projet sans fichiers"} if len(self.calls) == 1 else valid

    llm = RepairableLLM()
    result = generate_code_project(llm, objective="Crée un site")

    assert len(llm.calls) == 2
    assert "CORRECTION OBLIGATOIRE" in llm.calls[1]
    assert len(result["files"]) == 2


def test_codeur_fails_closed_when_model_is_not_configured():
    with pytest.raises(RuntimeError, match="Aucun modèle IA"):
        generate_code_project(None, objective="Crée une application")
