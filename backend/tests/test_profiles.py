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
