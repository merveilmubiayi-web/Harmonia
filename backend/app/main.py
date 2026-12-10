"""Point d'entrée FastAPI : uvicorn app.main:app --reload (depuis le dossier backend/)."""

import logging
from importlib.metadata import PackageNotFoundError, version

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routes import router


logger = logging.getLogger("harmonia.dependency_diagnostics")
_DIAGNOSTIC_PACKAGES = (
    "langgraph",
    "langgraph-checkpoint",
    "langgraph-checkpoint-postgres",
    "langchain-core",
)


def _log_dependency_versions() -> None:
    """Log package versions only when explicitly enabled; never logs env values."""
    settings = get_settings()
    enabled = str(
        __import__("os").environ.get("HARMONIA_DEPENDENCY_DIAGNOSTICS", "")
    ).strip().lower() in {"1", "true", "yes", "on"}
    if not enabled:
        return

    versions: dict[str, str] = {}
    for package in _DIAGNOSTIC_PACKAGES:
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = "NOT_INSTALLED"

    logger.warning(
        "HARMONIA_DEPENDENCY_DIAGNOSTICS packages=%s",
        versions,
    )


def create_app() -> FastAPI:
    _log_dependency_versions()
    settings = get_settings()
    application = FastAPI(title="AI TEAM API", version="0.2.0")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.include_router(router, prefix="/api/v1")

    @application.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "ai-team-api"}

    return application


app = create_app()
