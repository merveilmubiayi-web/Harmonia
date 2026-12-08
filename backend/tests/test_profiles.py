from uuid import UUID

import pytest
from pydantic import ValidationError

from app.schemas import ProfileUpdate


def test_profile_update_accepts_personal_section():
    payload = ProfileUpdate(personal={"display_name": "Merveil", "timezone": "Africa/Kinshasa"})
    assert payload.personal.display_name == "Merveil"
    assert payload.professional is None


def test_profile_update_accepts_professional_section():
    payload = ProfileUpdate(
        professional={
            "headline": "Développeur Full-Stack",
            "skills": ["Python", "React"],
            "experience": [{"role": "Développeur", "company": "Studio"}],
        }
    )
    assert payload.professional.skills == ["Python", "React"]


def test_profile_update_requires_at_least_one_section():
    with pytest.raises(ValidationError):
        ProfileUpdate()


def test_profile_update_enforces_field_limits():
    with pytest.raises(ValidationError):
        ProfileUpdate(personal={"display_name": "x" * 121})
    with pytest.raises(ValidationError):
        ProfileUpdate(professional={"skills": ["skill"] * 81})



def test_agent_context_loads_only_nonempty_professional_fields():
    from types import SimpleNamespace

    from app.services.profiles import load_agent_context

    class Result:
        def fetchone(self):
            return {
                "display_name": "Alex",
                "location": "Kinshasa",
                "preferred_language": "fr",
                "headline": "Développeur",
                "phone": None,
                "skills": ["Python", "React"],
                "summary": "",
            }

    class Connection:
        query = ""

        def execute(self, query, params):
            self.query = query
            assert params == ("user-123",)
            return Result()

    conn = Connection()
    context = load_agent_context(conn, SimpleNamespace(id="user-123"))

    assert context == {
        "display_name": "Alex",
        "location": "Kinshasa",
        "preferred_language": "fr",
        "headline": "Développeur",
        "skills": ["Python", "React"],
    }
    assert "phone" not in conn.query.lower()


def test_agent_context_is_empty_when_user_profile_does_not_exist():
    from types import SimpleNamespace

    from app.services.profiles import load_agent_context

    class Result:
        def fetchone(self):
            return None

    class Connection:
        def execute(self, query, params):
            return Result()

    assert load_agent_context(Connection(), SimpleNamespace(id="user-123")) == {}
