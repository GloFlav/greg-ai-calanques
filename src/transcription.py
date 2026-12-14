"""Transcription audio via Groq Whisper Large v3 Turbo (rapide, 0.02 EUR / min)."""

from pathlib import Path
from groq import Groq


_client: Groq | None = None


def _get_client() -> Groq:
    global _client
    if _client is None:
        _client = Groq()
    return _client


def transcribe_audio(audio_path: str | Path, language: str = "fr") -> str:
    """Transcrit un fichier audio en texte. Retourne '' en cas d'erreur."""
    audio_path = Path(audio_path)
    if not audio_path.exists():
        return ""
    client = _get_client()
    try:
        with open(audio_path, "rb") as f:
            response = client.audio.transcriptions.create(
                file=(audio_path.name, f.read()),
                model="whisper-large-v3-turbo",
                language=language,
                response_format="text",
            )
        if isinstance(response, str):
            return response.strip()
        return getattr(response, "text", "").strip()
    except Exception as e:
        return f"[TRANSCRIPTION ERROR: {e}]"
