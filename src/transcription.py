"""Transcription des vocaux, en local, avec historique.

Moteur : faster-whisper (Whisper execute sur la machine, sans cle ni service externe).
Chaque transcription est enregistree en base par empreinte du fichier : un vocal deja
transcrit n'est jamais refait. Groq n'est qu'un repli, si une cle est fournie et que le
moteur local est absent.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
from pathlib import Path

from .db import DEFAULT_DB_PATH, init_db

logger = logging.getLogger("greg.transcription")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS transcription (
    sha256 TEXT PRIMARY KEY,
    file_name TEXT,
    engine TEXT,
    language TEXT,
    duration_s REAL,
    text TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

_model = None


def _db(db_path: Path) -> sqlite3.Connection:
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_SCHEMA)
    return conn


def _decode(audio_path: Path):
    """Decode n'importe quel format (opus WhatsApp compris) en mono 16 kHz avec ffmpeg."""
    import subprocess
    import numpy as np

    raw = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(audio_path),
         "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def _local_transcribe(audio_path: Path) -> tuple[str, str, float, str]:
    """Retourne (texte, langue, duree, moteur). La langue est detectee (francais et anglais dans l'equipe)."""
    global _model
    from faster_whisper import WhisperModel

    name = os.getenv("WHISPER_MODEL", "small")
    if _model is None:
        _model = WhisperModel(name, device="cpu", compute_type="int8")
    segments, info = _model.transcribe(_decode(audio_path), vad_filter=True)
    text = " ".join(seg.text.strip() for seg in segments).strip()
    return text, info.language, float(info.duration), f"faster-whisper:{name}"


def _groq_transcribe(audio_path: Path) -> tuple[str, str, float, str]:
    from groq import Groq

    with open(audio_path, "rb") as f:
        response = Groq().audio.transcriptions.create(
            file=(audio_path.name, f.read()), model="whisper-large-v3-turbo", response_format="text",
        )
    text = response.strip() if isinstance(response, str) else getattr(response, "text", "").strip()
    return text, "", 0.0, "groq:whisper-large-v3-turbo"


def transcribe_audio(audio_path: str | Path, db_path: Path = DEFAULT_DB_PATH) -> str:
    """Transcrit un vocal. Lit d'abord l'historique ; sinon moteur local, puis repli Groq."""
    audio_path = Path(audio_path)
    if not audio_path.exists():
        return ""
    digest = hashlib.sha256(audio_path.read_bytes()).hexdigest()
    conn = _db(db_path)
    try:
        row = conn.execute("SELECT text FROM transcription WHERE sha256 = ?", (digest,)).fetchone()
        if row:
            return row[0]
        try:
            text, lang, duration, engine = _local_transcribe(audio_path)
        except ImportError:
            if not os.getenv("GROQ_API_KEY"):
                return "[VOCAL NON TRANSCRIT : installer faster-whisper (pip install faster-whisper)]"
            try:
                text, lang, duration, engine = _groq_transcribe(audio_path)
            except Exception as e:
                return f"[TRANSCRIPTION ERROR: {e}]"
        except Exception as e:
            return f"[TRANSCRIPTION ERROR: {e}]"
        if not text:
            return "[VOCAL SANS PAROLE DETECTEE]"
        conn.execute(
            "INSERT OR REPLACE INTO transcription (sha256, file_name, engine, language, duration_s, text) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (digest, audio_path.name, engine, lang, duration, text),
        )
        conn.commit()
        logger.info("Vocal transcrit (%s, %.0f s, %s) : %s", engine, duration, lang, audio_path.name)
        return text
    finally:
        conn.close()
