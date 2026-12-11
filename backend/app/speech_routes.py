"""Authenticated audio transcription endpoint for Harmonia voice input."""
import logging
from io import BytesIO

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from openai import APIConnectionError, APIStatusError, AsyncOpenAI, APITimeoutError

from app.auth import AuthUser, get_current_user
from app.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter()
MAX_AUDIO_BYTES = 25 * 1024 * 1024
ALLOWED_AUDIO_TYPES = {
    "audio/webm", "audio/ogg", "audio/mp4", "audio/m4a",
    "audio/mpeg", "audio/wav", "audio/x-wav",
}


@router.post("/speech/transcriptions")
async def transcribe_speech(
    audio: UploadFile = File(...),
    user: AuthUser = Depends(get_current_user),
) -> dict:
    settings = get_settings()
    api_key = settings.openrouter_api_key
    if not api_key:
        logger.error("Speech transcription unavailable: OPENROUTER_API_KEY is not configured")
        raise HTTPException(
            status_code=503,
            detail="La transcription vocale n'est pas configurée sur le serveur (clé OpenRouter absente).",
        )

    content_type = (audio.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_AUDIO_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Format audio non pris en charge. Réessaie avec WebM, MP4, OGG ou WAV.",
        )

    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="L'enregistrement audio est vide.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="L'enregistrement dépasse la limite de 25 Mo.")

    filename = audio.filename or "harmonia-voice.webm"
    try:
        # OpenAI-compatible client routed to OpenRouter's dedicated speech-to-text API.
        async with AsyncOpenAI(
            api_key=api_key,
            base_url=settings.openrouter_base_url,
            timeout=55.0,
            max_retries=1,
        ) as client:
            result = await client.audio.transcriptions.create(
                model="openai/whisper-1",
                file=(filename, BytesIO(data), content_type),
                language="fr",
                response_format="json",
            )
        transcript = (result.text or "").strip()
        if not transcript:
            raise HTTPException(status_code=422, detail="Aucune parole claire n'a été détectée.")
        return {"text": transcript}

    except HTTPException:
        raise
    except APIStatusError as exc:
        # Log only provider diagnostics; never log credentials, audio, or transcript data.
        provider_code = None
        if isinstance(exc.body, dict):
            error_body = exc.body.get("error")
            if isinstance(error_body, dict):
                provider_code = error_body.get("code") or error_body.get("type")
        logger.error(
            "OpenRouter speech transcription rejected: status=%s code=%s request_id=%s",
            exc.status_code,
            provider_code,
            getattr(exc, "request_id", None),
        )
        if exc.status_code == 401:
            raise HTTPException(
                status_code=503,
                detail="La clé OpenRouter est invalide. L'administrateur doit vérifier OPENROUTER_API_KEY dans Render.",
            ) from exc
        if exc.status_code == 402:
            raise HTTPException(
                status_code=503,
                detail="Le crédit OpenRouter est insuffisant pour la transcription. Vérifie le solde du compte.",
            ) from exc
        if exc.status_code == 429:
            raise HTTPException(
                status_code=503,
                detail="OpenRouter limite temporairement les transcriptions. Réessaie dans quelques instants.",
            ) from exc
        if exc.status_code in (400, 413, 415, 422):
            raise HTTPException(
                status_code=422,
                detail="OpenRouter n'a pas accepté ce fichier audio. Réessaie avec un enregistrement plus court.",
            ) from exc
        raise HTTPException(
            status_code=502,
            detail="OpenRouter a rencontré une erreur pendant la transcription. Réessaie dans quelques instants.",
        ) from exc
    except (APIConnectionError, APITimeoutError, TimeoutError) as exc:
        logger.warning("OpenRouter speech connection failed: error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Impossible de joindre OpenRouter pour le moment. Vérifie ta connexion puis réessaie.",
        ) from exc
