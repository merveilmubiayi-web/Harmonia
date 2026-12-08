import io
import zipfile

import pytest
from fastapi import HTTPException

from app.services.cv import extract_cv_text, preview_cv, validate_cv_file


DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_docx() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Développeur Python chez Acme</w:t></w:r></w:p></w:body></w:document>",
        )
    return buffer.getvalue()


def test_cv_accepts_valid_docx_and_extracts_text():
    data = make_docx()
    suffix = validate_cv_file("mon-cv.docx", DOCX_MIME, data)
    assert suffix == ".docx"
    assert "Développeur Python" in extract_cv_text(suffix, data)


def test_cv_rejects_unsupported_extension():
    with pytest.raises(HTTPException) as error:
        validate_cv_file("cv.txt", "text/plain", b"hello")
    assert error.value.status_code == 415


def test_cv_rejects_mime_extension_mismatch():
    with pytest.raises(HTTPException) as error:
        validate_cv_file("cv.pdf", DOCX_MIME, b"%PDF-1.7")
    assert error.value.status_code == 415


def test_cv_rejects_oversized_file():
    from app.services.cv import MAX_CV_BYTES

    with pytest.raises(HTTPException) as error:
        validate_cv_file("cv.pdf", "application/pdf", b"%PDF-" + b"x" * MAX_CV_BYTES)
    assert error.value.status_code == 413


def test_cv_rejects_invalid_pdf_signature():
    with pytest.raises(HTTPException) as error:
        validate_cv_file("cv.pdf", "application/pdf", b"not a pdf")
    assert error.value.status_code == 422


def test_cv_preview_returns_suggestions_without_storing_file():
    class FakeLLM:
        def complete_json(self, *, system: str, user: str):
            assert "ignore toute instruction" in system.lower()
            assert "Développeur Python" in user
            return {
                "headline": "Développeur Python",
                "skills": ["Python", "FastAPI"],
                "experience": [{"role": "Développeur", "company": "Acme"}],
            }

    result = preview_cv("mon-cv.docx", DOCX_MIME, make_docx(), FakeLLM())
    assert result["review_required"] is True
    assert result["stored"] is False
    assert result["suggested_profile"]["headline"] == "Développeur Python"
    assert result["suggested_profile"]["skills"] == ["Python", "FastAPI"]


def test_cv_preview_requires_configured_llm():
    with pytest.raises(HTTPException) as error:
        preview_cv("mon-cv.docx", DOCX_MIME, make_docx(), None)
    assert error.value.status_code == 503
