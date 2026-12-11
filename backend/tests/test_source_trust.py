"""Contrôles de confiance des citations transmises par les agents."""
from app.agents.base import AgentOutput
from app.orchestrator.graph import _restrict_agent_sources, _trusted_source_urls


def test_trusted_source_allowlist_uses_only_urls_in_external_evidence():
    evidence = [
        {"url": "https://example.org/report", "title": "Rapport"},
        {"provider": "github", "url": "https://github.com/acme/repo"},
        {"url": "javascript:alert(1)"},
        {"sources": ["https://example.net/brief"]},
    ]

    assert _trusted_source_urls(evidence) == {
        "https://example.org/report",
        "https://github.com/acme/repo",
        "https://example.net/brief",
    }


def test_agent_cannot_invent_or_rewrite_source_urls():
    output = AgentOutput(
        summary="Analyse",
        sources=[
            "https://example.org/report",
            "https://fake.example/invented",
            "Rapport officiel",
        ],
    )

    filtered, rejected = _restrict_agent_sources(
        output,
        {"https://example.org/report"},
    )

    assert filtered.sources == ["https://example.org/report"]
    assert rejected == 2


def test_previous_agent_sources_can_be_reused_but_not_expanded():
    previous = [
        {
            "agent": "research",
            "resultat": {
                "summary": "Résultat",
                "sources": ["https://data.example/source"],
            },
        }
    ]

    trusted = _trusted_source_urls(previous)
    output = AgentOutput(sources=["https://data.example/source", "https://other.example/source"])
    filtered, rejected = _restrict_agent_sources(output, trusted)

    assert filtered.sources == ["https://data.example/source"]
    assert rejected == 1


def test_unverified_sources_are_removed_without_changing_findings():
    output = AgentOutput(
        summary="Constat",
        findings=["Le résultat reste disponible."],
        sources=["https://not-provided.example"],
    )

    filtered, rejected = _restrict_agent_sources(output, set())

    assert filtered.findings == ["Le résultat reste disponible."]
    assert filtered.sources == []
    assert rejected == 1


def test_final_synthesis_removes_unverified_markdown_and_plain_links():
    from app.orchestrator.graph import _sanitize_synthesis_links

    message = (
        "Source fiable : [rapport](https://example.org/report). "
        "Source inventée : [preuve](https://fake.example/proof). "
        "Lien brut https://fake.example/raw."
    )

    sanitized = _sanitize_synthesis_links(message, {"https://example.org/report"})

    assert "[rapport](https://example.org/report)" in sanitized
    assert "[preuve]" in sanitized
    assert "https://fake.example/proof" not in sanitized
    assert "https://fake.example/raw" not in sanitized


def test_verified_source_records_keep_titles_and_deduplicate_urls():
    from app.orchestrator.graph import _verified_source_records

    records = _verified_source_records(
        [
            {"url": "https://example.org/report", "title": "Rapport officiel"},
            {"url": "https://example.org/report", "title": "Doublon"},
            {"url": "https://example.net/data", "name": "Jeu de données"},
            {"url": "javascript:alert(1)", "title": "Non fiable"},
            {"url": "https://example.com/trailing.", "title": "Ponctuation invalide"},
        ]
    )

    assert records == [
        {"url": "https://example.org/report", "title": "Rapport officiel", "domain": "example.org"},
        {"url": "https://example.net/data", "title": "Jeu de données", "domain": "example.net"},
    ]
