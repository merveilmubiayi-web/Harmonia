from app.services.recruitment import score_opportunity


def test_score_is_explainable_and_uses_only_available_criteria():
    result = score_opportunity(
        {"skills": ["Python", "React"], "location": "Kinshasa", "languages": ["French"]},
        {"requirements": ["Python", "React"], "location": "Kinshasa", "languages_required": ["French"]},
    )
    assert result["fit_score"] == 100
    assert result["fit_criteria"] == {"skills": 100, "location": 100, "languages": 100}
    assert "experience" in result["missing_data"]


def test_empty_profile_does_not_receive_a_fabricated_score():
    result = score_opportunity({}, {"requirements": ["Python"]})
    assert result["fit_score"] is None
    assert result["fit_criteria"] == {}


def test_remote_offer_can_match_a_different_city():
    result = score_opportunity({"location": "Kinshasa"}, {"location": "London", "remote": True})
    assert result["fit_score"] == 100
