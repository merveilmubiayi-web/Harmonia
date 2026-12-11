"""Authenticated audio transcription endpoint for Harmonia voice input."""
from io import BytesIO

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from openai import APIConnectionError, APIStatusError, OpenAI

from app.auth import AuthUser, get_current_user
from app.config import get_settings

router = APIRouter()
MAX_AUDIO_BYTES = 25 * 1024 * 1024
ALLOWED_AUDIO_TYPES = {
    "audio/webm", "audio/webm;codecs=opus", "audio/ogg", "audio/ogg;codecs=opus",
    "audio/mp4", "audio/m4a", "audio/mpeg", "audio/wav", "audio/x-wav",
}


@router.post("/speech/transcriptions")
async def transcribe_speech(
    audio: UploadFile = File(...),
    user: AuthUser = Depends(get_current_user),
) -> dict:
    settings = get_settings()
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="La transcription vocale nécessite une clé OpenAI configurée sur le serveur.")
    content_type = (audio.content_type or "").split(";")[0].strip().lower()
    if content_type not in {item.split(";")[0] for item in ALLOWED_AUDIO_TYPES}:
        raise HTTPException(status_code=415, detail="Format audio non pris en charge. Réessayez avec WebM, MP4, OGG ou WAV.")
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="L'enregistrement audio est vide.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="L'enregistrement dépasse la limite de 25 Mo.")
    filename = audio.filename or "harmonia-voice.webm"
    try:
        client = OpenAI(api_key=settings.openai_api_key, timeout=60.0, max_retries=1)
        result = client.audio.transcriptions.create(
            model="whisper-1",
            file=(filename, BytesIO(data), content_type),
            language="fr",
            response_format="json",
        )
        text = (result.text or "").strip()
        if not text:
            raise HTTPException(status_code=422, detail="Aucune parole claire n'a été détectée.")
        return {"text": text}
    except HTTPException:
        raise
    except (APIConnectionError, APIStatusError, TimeoutError) as exc:
        raise HTTPException(status_code=502, detail="Le service de transcription est momentanément indisponible.") from exc
