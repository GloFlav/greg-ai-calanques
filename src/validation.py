"""Validation cote code des outputs Claude : filtre hallucinations, verifie schema."""

import logging
import re
from typing import Any


logger = logging.getLogger("greg.validation")


VALID_CATEGORIES = {"urgent", "action_jour", "suivi", "info"}
MAX_ITEMS = 50
MAX_TITLE_LEN = 200
MAX_DESCRIPTION_LEN = 1500


_CODE_NEAR = re.compile(r"(\b(?:code|digicode|mot de passe)\b[^.;,\n]{0,40}?)\b(?!\d{1,2}h\d{0,2}\b)(?=[A-Z0-9]*\d)[A-Z0-9]{4,8}\b", re.I)


def mask_access_codes(text: str) -> str:
    """Masque un code d'acces cite juste apres le mot 'code' (filet de securite, en plus du prompt)."""
    return _CODE_NEAR.sub(lambda m: m.group(1) + "[code masqué]", text or "")


def validate_item(item: dict, known_source_ids: set[str]) -> dict | None:
    """Valide un item, retourne None s'il doit etre rejete."""
    if not isinstance(item, dict):
        logger.warning("Item rejete : pas un dict")
        return None

    title = item.get("title", "").strip()
    if not title:
        logger.warning("Item rejete : titre vide")
        return None
    title = mask_access_codes(title)[:MAX_TITLE_LEN]

    category = item.get("category", "").strip().lower()
    if category not in VALID_CATEGORIES:
        logger.warning(f"Item rejete : categorie invalide '{category}'")
        return None

    try:
        urgency_score = int(item.get("urgency_score", 0))
    except (TypeError, ValueError):
        logger.warning(f"Item '{title[:40]}' : urgency_score invalide, mis a 0")
        urgency_score = 0
    urgency_score = max(0, min(100, urgency_score))

    source_ids_raw = item.get("source_ids", [])
    if not isinstance(source_ids_raw, list):
        logger.warning(f"Item '{title[:40]}' : source_ids pas une liste, rejete")
        return None

    kept_sources = [sid for sid in source_ids_raw if isinstance(sid, str) and sid in known_source_ids]
    hallucinated = [sid for sid in source_ids_raw if isinstance(sid, str) and sid not in known_source_ids]

    if hallucinated:
        logger.warning(
            f"Item '{title[:40]}' : {len(hallucinated)} source_ids hallucines filtres : {hallucinated[:3]}"
        )

    if not kept_sources:
        logger.warning(f"Item '{title[:40]}' : aucune source valide, rejete (anti-hallucination)")
        return None

    description = mask_access_codes((item.get("description") or "").strip())[:MAX_DESCRIPTION_LEN]
    action_needed = mask_access_codes((item.get("action_needed") or "").strip())[:500]
    logement = (item.get("logement") or "").strip()[:60]
    assignee = (item.get("assignee") or "").strip()[:100]

    steps = []
    for st in (item.get("steps") or [])[:6]:
        if isinstance(st, dict) and str(st.get("action", "")).strip():
            steps.append({
                "owner": str(st.get("owner", "")).strip()[:40],
                "text": mask_access_codes(str(st.get("action", "")).strip())[:400],
            })

    return {
        "task_id": str(item.get("task_id") or "").strip()[:32] or None,
        "ai_steps": steps,
        "title": title,
        "category": category,
        "urgency_score": urgency_score,
        "description": description,
        "action_needed": action_needed,
        "logement": logement,
        "assignee": assignee,
        "source_ids": kept_sources,
        "deadline": (item.get("deadline") or "").strip().replace(" 00h00", "").replace(" 23h59", "")[:60],
        "last_event_at": (item.get("last_event_at") or "").strip()[:40],
        "resolved": bool(item.get("resolved", False)),
    }


def validate_analysis(analysis_result: dict, known_source_ids: set[str]) -> dict:
    """Valide tout le resultat d'analyse, filtre les items invalides."""
    if not isinstance(analysis_result, dict):
        logger.error("analysis_result n'est pas un dict, retourne vide")
        return {"briefing": "", "items": []}

    briefing = str(analysis_result.get("briefing", ""))[:1000]
    items_raw = analysis_result.get("items", [])
    if not isinstance(items_raw, list):
        items_raw = []

    items_raw = items_raw[:MAX_ITEMS]

    kept: list[dict] = []
    for item in items_raw:
        validated = validate_item(item, known_source_ids)
        if validated:
            kept.append(validated)

    rejected = len(items_raw) - len(kept)
    if rejected:
        logger.info(f"Validation : {rejected}/{len(items_raw)} items rejetes")

    headlines = []
    for h in (analysis_result.get("headlines") or [])[:4]:
        if isinstance(h, dict) and str(h.get("text", "")).strip():
            headlines.append({
                "keyword": mask_access_codes(str(h.get("keyword", "")).strip())[:40],
                "text": mask_access_codes(str(h.get("text", "")).strip())[:200],
            })

    return {"briefing": mask_access_codes(briefing), "headlines": headlines, "items": kept}
