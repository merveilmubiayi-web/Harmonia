from app.services.marketplaces import search_domains_for_query


def test_upwork_search_is_restricted_to_upwork_domain():
    assert search_domains_for_query("Trouve des missions freelance sur Upwork") == ["upwork.com"]


def test_generic_freelance_search_covers_marketplaces():
    domains = search_domains_for_query("Trouve des missions freelance en développement")
    assert "upwork.com" in domains
    assert "fiverr.com" in domains
    assert "freelancer.com" in domains
    assert "malt.com" in domains


def test_linkedin_and_upwork_can_be_combined():
    assert search_domains_for_query("Compare LinkedIn et Upwork") == ["linkedin.com", "upwork.com"]


def test_unrelated_query_does_not_force_marketplace_domains():
    assert search_domains_for_query("Analyse les tendances économiques") == []


def test_job_search_targets_drc_and_international_job_sources():
    domains = search_domains_for_query("Trouve des offres d’emploi de développeur à Kinshasa")
    assert "emploi.cd" in domains
    assert "linkedin.com" in domains
    assert "tocongo.com" in domains
    assert "reliefweb.int" in domains
    assert "careers.un.org" in domains
