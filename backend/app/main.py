"""Point d'entrée FastAPI : uvicorn app.main:app --reload (depuis le dossier backend/)."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routes import router\nfrom app.speech_routes import router as speech_router


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(title="AI TEAM API", version="0.2.0")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.include_router(router, prefix="/api/v1")\n    application.include_router(speech_router, prefix="/api/v1")

    @application.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "ai-team-api"}

    return application


app = create_app()
