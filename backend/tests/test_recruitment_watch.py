from app.services.recruitment_watch import calculate_fit_score, _profile_query


def test_fit_score_uses_server_side_weighted_dimensions():
    assert calculate_fit_score({
        "skills": 100, "experience": 100, "education": 100,
        "location_mode": 100, "languages": 100, "other": 100,
    }) == 100
    assert calculate_fit_score({
        "skills": 90, "experience": 80, "education": 70,
        "location_mode": 100, "languages": 50, "other": 60,
    }) == 80


def test_fit_score_rejects_missing_or_out_of_range_dimensions():
    assert calculate_fit_score({"skills": 100}) is None
    assert calculate_fit_score({
        "skills": 120, "experience": 80, "education": 70,
        "location_mode": 100, "languages": 50, "other": 60,
    }) is None


def test_profile_query_uses_professional_preferences_and_location():
    query = _profile_query({
        "headline": "Développeur full-stack", "skills": ["React", "Python"],
        "location": "Kinshasa", "job_preferences": {"roles": ["Développeur junior"]},
    })
    assert "Développeur junior" in query
    assert "React" in query
    assert "Kinshasa" in query
