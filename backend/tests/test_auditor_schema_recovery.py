from pydantic import ValidationError
import pytest

from app.agents.specialists import run_agent


class SequenceLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete_json(self, *, system, user):
        self.calls.append({"system": system, "user": user})
        return self.responses.pop(0)


def test_general_auditor_repairs_one_invalid_structured_response():
    llm = SequenceLLM([
        {"summary": [], "findings": []},
        {
            "summary": "Les résultats précédents sont cohérents.",
            "findings": ["Le code généré a été contrôlé."],
            "sources": [],
            "missing_data": [],
            "risks": [],
            "opportunities": [],
            "visuals": [],
            "actions": [],
        },
    ])

    result = run_agent(
        "auditor",
        "Vérifie les résultats de la mission.",
        [{"agent": "code_auditor", "statut": "terminee"}],
        llm,
        "Crée un site web.",
    )

    assert result.summary == "Les résultats précédents sont cohérents."
    assert len(llm.calls) == 2
    assert "CORRECTION OBLIGATOIRE" in llm.calls[1]["system"]


def test_other_specialists_keep_their_existing_single_attempt_contract():
    llm = SequenceLLM([{"summary": [], "findings": []}])

    with pytest.raises(ValidationError):
        run_agent("analyst", "Analyse ces résultats.", [], llm, "Analyse.")

    assert len(llm.calls) == 1


def test_general_auditor_fails_closed_after_one_invalid_repair():
    llm = SequenceLLM([
        {"summary": [], "findings": []},
        {"summary": [], "findings": []},
    ])

    with pytest.raises(ValidationError):
        run_agent("auditor", "Vérifie.", [], llm, "Vérifie.")

    assert len(llm.calls) == 2
