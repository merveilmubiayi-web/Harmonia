"""Qualité et honnêteté de la synthèse de secours d'ATLAS."""
from app.orchestrator.graph import _plain_summary


def test_partial_synthesis_preserves_findings_risks_missing_data_and_sources():
    tasks = [
        {
            "agent_key": "research",
            "title": "Recherche",
            "status": "completed",
            "output": {
                "summary": "Deux éléments documentés ont été trouvés.",
                "findings": ["Le rapport officiel confirme la tendance."],
                "risks": ["Les données locales restent incomplètes."],
                "missing_data": ["Il manque les chiffres du dernier trimestre."],
                "sources": ["https://example.org/official-report"],
            },
        },
        {
            "agent_key": "analyst",
            "title": "Analyse",
            "status": "failed",
            "output": {"message": "Erreur simulée"},
        },
    ]

    result = _plain_summary(tasks)

    assert "### Constats" in result
    assert "Le rapport officiel confirme la tendance." in result
    assert "### Risques et réserves" in result
    assert "Les données locales restent incomplètes." in result
    assert "### Informations manquantes" in result
    assert "Il manque les chiffres du dernier trimestre." in result
    assert "https://example.org/official-report" in result
    assert "1 étape(s) ont échoué" in result
    assert "Agent Recherche" not in result
    assert "Agent Analyste" not in result


def test_partial_synthesis_does_not_present_failed_task_as_a_finding():
    result = _plain_summary([
        {
            "agent_key": "research",
            "title": "Recherche",
            "status": "failed",
            "output": {"message": "Provider down"},
        }
    ])

    assert "Aucun constat exploitable" in result
    assert "Aucune tâche n'a produit de résultat validé." in result
    assert "Provider down" not in result
