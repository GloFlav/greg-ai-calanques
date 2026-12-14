"""Webhook WhatsApp Business API (format Meta Cloud API).

Format reel documente ici : developers.facebook.com/docs/whatsapp/cloud-api/webhooks

Signature HMAC-SHA256 obligatoire dans X-Hub-Signature-256 pour authentifier Meta.
Challenge GET au setup pour verifier l'endpoint.
"""

import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, asdict


logger = logging.getLogger("greg.whatsapp")


META_VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN", "greg-ai-verify")
META_APP_SECRET = os.getenv("META_APP_SECRET", "")

INBOX_PATH = Path(__file__).resolve().parent.parent / "output" / "whatsapp_inbox.jsonl"


@dataclass
class WhatsAppMessage:
    message_id: str
    from_number: str
    timestamp: str
    sender_name: str
    message_type: str
    text: str
    media_url: str | None = None
    media_mime: str | None = None


def verify_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Verifie la signature Meta X-Hub-Signature-256 en temps constant."""
    if not META_APP_SECRET:
        logger.warning("META_APP_SECRET non defini, signature non verifiee (dev seulement)")
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        META_APP_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def verify_challenge(mode: str | None, token: str | None, challenge: str | None) -> str | None:
    """Verification initiale GET de Meta pour approuver l'endpoint."""
    if mode == "subscribe" and token == META_VERIFY_TOKEN and challenge:
        logger.info("Verification Meta webhook OK")
        return challenge
    logger.warning(f"Verification webhook refusee : mode={mode}, token_match={token == META_VERIFY_TOKEN}")
    return None


def parse_meta_payload(payload: dict) -> list[WhatsAppMessage]:
    """Parse un payload format Meta Cloud API en messages normalises."""
    messages: list[WhatsAppMessage] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            contacts_by_wa = {c.get("wa_id"): c.get("profile", {}).get("name", "") for c in value.get("contacts", [])}
            for msg in value.get("messages", []):
                wa_id = msg.get("from", "")
                msg_type = msg.get("type", "unknown")
                text = ""
                media_url = None
                media_mime = None
                if msg_type == "text":
                    text = msg.get("text", {}).get("body", "")
                elif msg_type == "audio":
                    audio = msg.get("audio", {})
                    media_url = audio.get("id")
                    media_mime = audio.get("mime_type")
                    text = f"[VOCAL id={media_url}]"
                elif msg_type == "image":
                    image = msg.get("image", {})
                    media_url = image.get("id")
                    media_mime = image.get("mime_type")
                    text = image.get("caption", f"[IMAGE id={media_url}]")
                elif msg_type == "document":
                    doc = msg.get("document", {})
                    media_url = doc.get("id")
                    media_mime = doc.get("mime_type")
                    text = f"[DOC {doc.get('filename', 'sans nom')}]"
                messages.append(WhatsAppMessage(
                    message_id=msg.get("id", ""),
                    from_number=wa_id,
                    timestamp=msg.get("timestamp", ""),
                    sender_name=contacts_by_wa.get(wa_id, wa_id),
                    message_type=msg_type,
                    text=text,
                    media_url=media_url,
                    media_mime=media_mime,
                ))
    return messages


def persist_messages(messages: list[WhatsAppMessage]):
    """Appende les messages recus dans un fichier JSONL pour consommation par le pipeline."""
    INBOX_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(INBOX_PATH, "a", encoding="utf-8") as f:
        for m in messages:
            f.write(json.dumps({
                **asdict(m),
                "received_at": datetime.utcnow().isoformat(),
            }, ensure_ascii=False) + "\n")
    logger.info(f"{len(messages)} messages WhatsApp persistes dans {INBOX_PATH}")


def load_inbox(since_iso: str | None = None) -> list[dict]:
    """Charge les messages WhatsApp recus (toutes sources via webhook)."""
    if not INBOX_PATH.exists():
        return []
    out = []
    with open(INBOX_PATH, encoding="utf-8") as f:
        for line in f:
            try:
                msg = json.loads(line.strip())
                if since_iso and msg.get("received_at", "") < since_iso:
                    continue
                out.append(msg)
            except json.JSONDecodeError:
                continue
    return out
