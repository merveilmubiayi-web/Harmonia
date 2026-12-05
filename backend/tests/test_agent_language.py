import json
from unittest.mock import Mock

from app.agents.specialists import run_agent


def test_agent_receives_original_request_as_language_reference():
    llm = Mock()
    llm.complete_json.return_value = {
        "summary": "Résultat en français",
        "findings": [],
        "sources": [],
        "missing_data": [],
        "risks": [],
    }

    run_agent(
        "research",
        "Search for urban challenges and summarize the sources.",
        [],
        llm,
        original_request="Donne-moi les problèmes réels à Kinshasa.",
    )

    call = llm.complete_json.call_args
    payload = json.loads(call.kwargs["user"])
    assert payload["demande_originale"] == "Donne-moi les problèmes réels à Kinshasa."
    assert "même langue que la demande originale" in call.kwargs["system"]
