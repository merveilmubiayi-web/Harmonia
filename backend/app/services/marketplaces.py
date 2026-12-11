"""Routage des recherches publiques vers les plateformes professionnelles autorisées.

Ce module ne se connecte pas aux comptes des plateformes et ne contourne pas
leurs contrôles. Il prépare uniquement des filtres de domaines pour le moteur
de recherche Web configuré côté serveur.
"""

from __future__ import annotations

MARKETPLACE_DOMAINS: dict[str, tuple[str, ...]] = {
    "upwork": ("upwork.com",),
    "fiverr": ("fiverr.com",),
    "freelancer": ("freelancer.com",),
    "malt": ("malt.com",),
    "peopleperhour": ("peopleperhour.com",),
    "contra": ("contra.com",),
    "emploi_cd": ("emploi.cd",),
    "tocongo": ("tocongo.com",),
    "reliefweb": ("reliefweb.int",),
    "impactpool": ("impactpool.org",),
    "unjobs": ("unjobs.org",),
    "careers_un": ("careers.un.org", "jobs.un.org"),
}

ALL_MARKETPLACE_DOMAINS = tuple(
    domain for domains in MARKETPLACE_DOMAINS.values() for domain in domains
)


def search_domains_for_query(query: str) -> list[str]:
    """Retourne des domaines ciblés pour une requête sans imposer de faux statut connecté."""
    lowered = query.casefold()
    selected: list[str] = []
    is_job_query = any(term in lowered for term in ("emploi", "job", "recrut", "offre", "stage", "candidature", "poste"))
    if "linkedin" in lowered or is_job_query:
        selected.append("linkedin.com")
    if is_job_query:
        selected.extend(["emploi.cd", "tocongo.com", "reliefweb.int", "impactpool.org", "unjobs.org", "careers.un.org", "jobs.un.org"])

    named = [
        domain
        for platform, domains in MARKETPLACE_DOMAINS.items()
        if platform in lowered
        for domain in domains
    ]
    if named:
        selected.extend(named)
    elif any(term in lowered for term in ("freelance", "mission indépendante", "plateforme freelance")):
        selected.extend(ALL_MARKETPLACE_DOMAINS)

    return list(dict.fromkeys(selected))
