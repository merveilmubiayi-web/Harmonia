from app.services.recruitment import score_opportunity


def test_score_is_explainable_and_uses_only_available_criteria():
    result = score_opportunity(
        {"skills": ["Python", "React"], "location": "Kinshasa", "languages": ["French"]},
        {"requirements": ["Python", "React"], "location": "Kinshasa", "languages_required": ["French"]},
    )
    assert result["fit_score"] == 100
    assert result["fit_criteria"] == {"skills": 100, "location": 100, "languages": 100}
    assert "experience" in result["missing_data"]
    assert "probabilité" not in result["fit_summary"].lower()


def test_empty_profile_does_not_receive_a_fabricated_score():
    result = score_opportunity({}, {"requirements": ["Python"]})
    assert result["fit_score"] is None
    assert result["fit_criteria"] == {}


def test_remote_offer_can_match_a_different_city():
    result = score_opportunity(
        {"location": "Kinshasa"},
        {"location": "London", "remote": True},
    )
    assert result["fit_score"] == 100
    assert result["fit_criteria"]["location"] == 100


def test_partial_data_renormalizes_only_observed_criteria():
    result = score_opportunity(
        {"skills": ["Python"]},
        {"requirements": ["Python", "React"]},
    )
    assert result["fit_score"] == 50
    assert result["fit_criteria"] == {"skills": 50}
    assert set(result["missing_data"]) == {
        "experience", "education", "location", "languages", "other_requirements"
    }
