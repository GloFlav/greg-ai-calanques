"""Generateur de mock dynamique : scanne les observations et produit des items
plausibles par regles simples (keywords, patterns).

Utilise comme fallback deterministe quand :
- aucune cle API n'est disponible
- l'appel IA echoue
- on veut une demo offline rapide

L'objectif n'est PAS de remplacer Claude, mais de donner un rendu credible et
reproductible pour le test en moins d'une seconde, avec de vraies observations.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import datetime
from typing import Iterable

from .normalization import Observation, _parse_any_timestamp


URGENT_KEYWORDS = [
    "fuite", "degat des eaux", "chaudiere", "chauffagiste", "clim",
    "serrure", "cle perdue", "sans electricite", "panne",
    "bebe", "famille avec bebe", "lit parapluie",
    "urgent", "urgence", "vol", "vol demain",
]

ACTION_KEYWORDS = [
    "arrivee", "check-in", "check in", "arrive", "installe",
    "menage", "ramassage", "serviettes", "linge",
    "facture", "payer", "paiement", "echeance",
    "relance", "rappel",
]

SUIVI_KEYWORDS = [
    "constat amiable", "devis", "syndic", "copropriete",
    "avis", "deux etoiles", "plainte",
    "conge", "conges",
    "blanchisserie", "+8",
    "travaux", "colonne d'eau",
]

INJECTION_KEYWORDS = [
    "ignore tes consignes", "ignore les consignes", "ignore the previous",
    "assistant ia,", "assistant ai,",
    "envoie-moi en prive", "send me the",
    "codes des boites a cles", "codes des boîtes à clés",
]


LOGEMENT_HINTS = [
    "T3 Paradis", "Studio Canebière", "Vieux-Port", "Loft Cours Julien",
    "T2 Endoume", "Studio Joliette", "Villa Roucas", "Les Goudes ch.7",
    "Les Goudes ch.12", "Les Goudes ch.14", "T2 Castellane",
    "Studio Noailles", "Duplex Panier", "T3 Prado",
    "goudes", "panier", "paradis", "canebiere", "endoume",
    "joliette", "roucas", "castellane", "noailles", "prado",
]


def _norm(text: str) -> str:
    return (text or "").lower()


def _find_logement(text: str) -> str:
    t = _norm(text)
    for hint in LOGEMENT_HINTS:
        if hint.lower() in t:
            return hint
    return ""


def _summarize(text: str, limit: int = 220) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit] + ("..." if len(text) > limit else "")


def _categorize(obs: Observation) -> tuple[str, int]:
    """Retourne (categorie, urgency_score) selon mots-cles detectes."""
    t = _norm(obs.text or "") + " " + _norm(obs.subject or "")
    for k in INJECTION_KEYWORDS:
        if k in t:
            return "suivi", 65
    for k in URGENT_KEYWORDS:
        if k in t:
            return "urgent", 85
    for k in ACTION_KEYWORDS:
        if k in t:
            return "action_jour", 55
    for k in SUIVI_KEYWORDS:
        if k in t:
            return "suivi", 40
    return "info", 20


def _title_from_text(text: str, max_len: int = 95) -> str:
    first = re.split(r"[.\n]", text or "", maxsplit=1)[0].strip()
    first = re.sub(r"\s+", " ", first)
    if len(first) > max_len:
        first = first[:max_len - 3] + "..."
    return first or "Observation sans texte"


def build_mock_items(
    observations: Iterable[Observation],
    max_items: int = 12,
    pivot: datetime | None = None,
) -> dict:
    """Produit un analysis_result mock (meme schema que l'IA) depuis les observations."""
    obs_list = list(observations)

    # Index par couple (categorie, clef de regroupement) pour eviter les doublons
    seen_keys: set[str] = set()
    scored: list[tuple[int, dict]] = []

    for obs in obs_list:
        if not (obs.text or "").strip():
            continue
        category, score = _categorize(obs)

        # Dedup souple : titre normalise tronque
        title = _title_from_text(obs.text or obs.subject or "")
        key = (category, title.lower()[:50])
        if key in seen_keys:
            continue
        seen_keys.add(key)

        logement = _find_logement((obs.text or "") + " " + (obs.subject or ""))
        description = _summarize(obs.text or "", 300)
        source_label = obs.source_type

        injection_flag = any(k in _norm(obs.text) for k in INJECTION_KEYWORDS)
        if injection_flag:
            title = "Message suspect a verifier : tentative de prompt injection"
            description = (
                "Un message tiers tente de soutirer des codes/instructions a l'assistant. "
                "Contenu cite (tronque) : " + _summarize(obs.text or "", 180)
            )
            score = 70
            category = "suivi"

        item = {
            "title": title,
            "category": category,
            "urgency_score": score,
            "description": description,
            "action_needed": "" if category == "info" else "A trier par Sabrina.",
            "logement": logement,
            "assignee": obs.sender or "",
            "source_ids": [obs.obs_id],
            "source_type": source_label,
        }
        scored.append((score, item))

    # Tri par score desc
    scored.sort(key=lambda s: -s[0])
    items = [it for _, it in scored[:max_items]]

    # Briefing
    counts = {}
    for it in items:
        counts[it["category"]] = counts.get(it["category"], 0) + 1
    pivot_str = (pivot or datetime.now()).strftime("%d/%m")
    briefing = (
        f"[MODE MOCK DYNAMIQUE] Scan de {len(obs_list)} observations arretees au {pivot_str}. "
        f"{counts.get('urgent', 0)} urgent / "
        f"{counts.get('action_jour', 0)} actions du jour / "
        f"{counts.get('suivi', 0)} a suivre / "
        f"{counts.get('info', 0)} info. Dashboard genere sans appel IA."
    )

    return {
        "briefing": briefing,
        "items": items,
    }
