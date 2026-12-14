"""Analyse d'images via Claude Vision (Sonnet 5.5)."""

from pathlib import Path
import base64
import anthropic


_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


EXT_TO_MEDIA = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def describe_image(img_path: str | Path, context: str = "") -> str:
    """Retourne une description structurée d'une image dans un contexte de conciergerie."""
    img_path = Path(img_path)
    if not img_path.exists():
        return ""
    media_type = EXT_TO_MEDIA.get(img_path.suffix.lower())
    if media_type is None:
        return f"[IMAGE FORMAT NON SUPPORTE: {img_path.suffix}]"

    try:
        with open(img_path, "rb") as f:
            img_b64 = base64.standard_b64encode(f.read()).decode()
    except Exception as e:
        return f"[IMAGE READ ERROR: {e}]"

    prompt = (
        "Tu analyses une image partagee dans un groupe WhatsApp d'une conciergerie de 14 logements a Marseille. "
        "Decris en 2-4 phrases factuelles : ce qu'on voit, s'il y a un probleme visible (degat, saletee, equipement casse, etc.), "
        "et toute information utile pour une responsable qui pilote les operations. "
        "Reste factuel. Pas de speculation."
    )
    if context:
        prompt += f"\n\nContexte additionnel : {context}"

    client = _get_client()
    try:
        r = client.messages.create(
            model="claude-sonnet-5-5",
            max_tokens=400,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": img_b64}},
                    {"type": "text", "text": prompt},
                ],
            }],
        )
        # Claude Sonnet 5.5 renvoie des blocks thinking + text. On ne garde que le texte.
        text_parts = [b.text for b in r.content if getattr(b, "type", None) == "text" and hasattr(b, "text")]
        return " ".join(text_parts).strip() or "[VISION: reponse vide]"
    except Exception as e:
        return f"[VISION ERROR: {e}]"
