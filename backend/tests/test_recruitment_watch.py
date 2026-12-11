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


def test_recruitment_watch_settings_are_private_and_opt_in(api, people):
    owner_id, owner_email = people["owner"]
    owner = api.as_user(owner_id, owner_email)

    initial = owner.get("/api/v1/me/recruitment-watch")
    assert initial.status_code == 200
    assert initial.json()["enabled"] is False
    assert initial.json()["frequency"] == "twice_daily"
    assert initial.json()["min_fit_score"] == 75

    updated = owner.client.put(
        "/api/v1/me/recruitment-watch",
        json={"enabled": True, "min_fit_score": 75},
        headers=owner.headers,
    )
    assert updated.status_code == 200
    assert updated.json()["enabled"] is True
    assert updated.json()["min_fit_score"] == 75

    invalid = owner.client.put(
        "/api/v1/me/recruitment-watch",
        json={"enabled": True, "min_fit_score": 101},
        headers=owner.headers,
    )
    assert invalid.status_code == 422


def test_notification_inbox_is_scoped_to_authenticated_user(api, people, db):
    owner_id, owner_email = people["owner"]
    outsider_id, outsider_email = people["outsider"]
    db.execute(
        """insert into public.user_notifications
           (user_id, notification_type, title, body, dedupe_key)
           values (%s, 'recruitment_match', 'Offre', 'Correspondance 94 points', 'recruitment:test-url')""",
        (owner_id,),
    )

    owner = api.as_user(owner_id, owner_email)
    outsider = api.as_user(outsider_id, outsider_email)
    assert len(owner.get("/api/v1/me/notifications").json()) == 1
    assert outsider.get("/api/v1/me/notifications").json() == []
