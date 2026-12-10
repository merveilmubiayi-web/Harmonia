"""Simulation de 20 missions métier : couverture de routage et de format de sortie des spécialistes.

Ces tests utilisent un faux LLM déterministe : aucune API externe ni action réelle n'est appelée.
"""
import pytest

from app.agents.specialists import AGENT_SPECS, run_agent
from app.orchestrator.planner import build_plan


SCENARIOS = [
    ("étude de marché", "Recherche les tendances du marché et les concurrents", "research"),
    ("service client", "Traite cette réclamation et prépare une réponse au client", "support"),
    ("rédaction", "Rédige un article de présentation du nouveau service", "writer"),
    ("vente", "Construis une stratégie commerciale pour augmenter les ventes", "business"),
    ("recrutement", "Recherche des offres d'emploi et classe les candidatures", "research"),
    ("droit", "Analyse ce contrat et ses clauses juridiques", "legal_advisor"),
    ("développement", "Développe une application web de gestion", "coder"),
    ("cybersécurité", "Effectue un audit de sécurité informatique de cette API", "security_auditor"),
    ("qualité logicielle", "Fais une revue de code et relève les défauts", "code_auditor"),
    ("analyse de données", "Analyse ces données et calcule les indicateurs", "analyst"),
    ("finance", "Analyse les chiffres du budget et compare les dépenses", "analyst"),
    ("marketing", "Prépare une campagne email et une stratégie de marketing", "business"),
    ("communication", "Rédige une présentation professionnelle et sa mise en page", "writer"),
    ("gestion de projet", "Fais le bilan du projet, les risques et les indicateurs", "analyst"),
    ("veille concurrentielle", "Recherche les actualités et les sources des concurrents", "research"),
    ("logistique", "Compare les données de livraison et analyse les retards", "analyst"),
    ("ressources humaines", "Recherche des offres et des postes pour un recrutement", "research"),
    ("commerce en ligne", "Développe un site web e-commerce avec panier", "coder"),
    ("formation", "Rédige un cours et une présentation pédagogique", "writer"),
    ("conformité sécurité", "Évalue les vulnérabilités et la sécurité informatique", "security_auditor"),
]


class DeterministicLLM:
    def complete_json(self, *, system, user):
        return {
            "summary": "Synthèse simulée, limitée aux éléments fournis.",
            "findings": ["Constat simulé : les données doivent être vérifiées."],
            "sources": [],
            "missing_data": ["Données réelles et sources à fournir."],
            "risks": ["Ne pas exécuter d'action externe sans validation."],
            "opportunities": [],
            "visuals": [],
        }


@pytest.mark.parametrize("domain,prompt,expected_agent", SCENARIOS, ids=[item[0] for item in SCENARIOS])
def test_simulated_mission_routes_to_relevant_specialist_and_returns_structured_output(domain, prompt, expected_agent):
    plan, mode = build_plan(prompt, None)
    selected = {task.agent_key for task in plan}
    assert expected_agent in selected, f"{domain}: {selected}"
    assert selected <= set(AGENT_SPECS) | {"auditor"}

    specialist = next((key for key in selected if key != "auditor"), expected_agent)
    output = run_agent(
        specialist,
        prompt,
        previous_results=[],
        llm=DeterministicLLM(),
        original_request=prompt,
    )
    assert output.summary
    assert isinstance(output.findings, list)
    assert isinstance(output.risks, list)
    assert output.sources == []
