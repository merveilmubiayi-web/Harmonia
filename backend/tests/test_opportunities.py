from uuid import UUID

from app.services.opportunities import save_research_results


def _insert_opportunity(db, user_id, url="https://jobs.example.test/role-1"):
    return db.execute(
        """
        insert into public.job_opportunities (user_id, title, source_url, fit_score)
        values (%s, 'Développeur Python', %s, 82)
        returning id
        """,
        (user_id, url),
    ).fetchone()["id"]


def test_opportunities_are_private_to_their_owner(api, db, people):
    owner_id, owner_email = people["owner"]
    outsider_id, outsider_email = people["outsider"]
    opportunity_id = _insert_opportunity(db, owner_id)

    own = api.as_user(owner_id, owner_email).get("/api/v1/me/opportunities")
    other = api.as_user(outsider_id, outsider_email).get("/api/v1/me/opportunities")

    assert own.status_code == 200
    assert len(own.json()) == 1
    assert own.json()[0]["id"] == str(opportunity_id)
    assert other.status_code == 200
    assert other.json() == []


def test_owner_can_update_opportunity_pipeline_status(api, db, people):
    owner_id, owner_email = people["owner"]
    opportunity_id = _insert_opportunity(db, owner_id)

    response = api.as_user(owner_id, owner_email).patch(
        f"/api/v1/me/opportunities/{opportunity_id}",
        json={"status": "shortlisted"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "shortlisted"


def test_user_cannot_update_another_users_opportunity(api, db, people):
    owner_id, _ = people["owner"]
    outsider_id, outsider_email = people["outsider"]
    opportunity_id = _insert_opportunity(db, owner_id)

    response = api.as_user(outsider_id, outsider_email).patch(
        f"/api/v1/me/opportunities/{opportunity_id}",
        json={"status": "applied"},
    )

    assert response.status_code == 404


def test_research_saves_only_direct_http_job_urls_and_deduplicates(db, people):
    from uuid import uuid4

    from app.services.opportunities import save_research_results

    user_id, _ = people["owner"]
    mission_id = uuid4()
    db.execute(
        "insert into public.organizations (id, name, created_by) values (%s, 'Jobs test', %s)",
        (uuid4(), user_id),
    )
    # Mission relation is nullable for direct service testing; a fake mission id must not be stored.
    saved = save_research_results(
        db,
        user_id=user_id,
        mission_id=None,
        opportunities=[
            {"title": "Développeur Python", "url": "https://jobs.example.test/python", "fit_score": 90},
            {"title": "Page générale", "url": "javascript:alert(1)"},
            {"title": "", "url": "https://jobs.example.test/no-title"},
        ],
    )
    assert saved == 1
    again = save_research_results(
        db,
        user_id=user_id,
        mission_id=None,
        opportunities=[
            {"title": "Développeur Python confirmé", "url": "https://jobs.example.test/python", "fit_score": 94},
        ],
    )
    assert again == 1
    rows = db.execute(
        "select title, fit_score, status from public.job_opportunities where user_id = %s",
        (user_id,),
    ).fetchall()
    assert rows == [{"title": "Développeur Python confirmé", "fit_score": 94, "status": "saved"}]
