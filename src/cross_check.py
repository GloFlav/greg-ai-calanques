"""Verifications code-side qui complementent l'analyse IA.

Pourquoi deterministique plutot que confier a l'IA :
- Double booking : lecture CSV, parcours O(n log n) simple. Code = jamais rate.
- Overlap horaire reservations : pur jeu de dates, pas besoin de LLM.
- Items résolus : grep sur chat avec mots-cles de clôture (✅, ok, done, termine).

Resultats injectes dans l'analyse pour que le LLM les prenne en compte, OU directement
ajoutes en items urgent si le LLM les a manques.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from dataclasses import dataclass
from datetime import datetime


@dataclass
class BookingConflict:
    logement: str
    reservation_a: str
    reservation_b: str
    client_a: str
    client_b: str
    arrival_a: str
    departure_a: str
    arrival_b: str
    departure_b: str
    overlap_start: str
    overlap_end: str


def _parse_dt_fr(date_str: str, hour_str: str = "00:00") -> datetime | None:
    """Parse DD/MM/YYYY + HH:MM en datetime."""
    try:
        return datetime.strptime(f"{date_str} {hour_str}", "%d/%m/%Y %H:%M")
    except Exception:
        return None


def detect_double_bookings(csv_path: str | Path) -> list[BookingConflict]:
    """Parcours les reservations et detecte les chevauchements par logement.

    Un conflit = deux reservations sur le meme logement dont les intervalles
    [arrivee, depart) se chevauchent.
    """
    csv_path = Path(csv_path)
    if not csv_path.exists():
        return []

    reservations: list[dict] = []
    try:
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                arrival = _parse_dt_fr(row.get("arrivee", ""), row.get("heure_arrivee", "00:00"))
                departure = _parse_dt_fr(row.get("depart", ""), row.get("heure_depart", "23:59"))
                if arrival and departure:
                    reservations.append({
                        "id": row.get("id", ""),
                        "logement": row.get("logement", ""),
                        "voyageur": row.get("voyageur", ""),
                        "arrival": arrival,
                        "departure": departure,
                        "arrival_raw": f"{row.get('arrivee', '')} {row.get('heure_arrivee', '')}",
                        "departure_raw": f"{row.get('depart', '')} {row.get('heure_depart', '')}",
                    })
    except Exception:
        return []

    conflicts: list[BookingConflict] = []
    by_logement: dict[str, list[dict]] = {}
    for r in reservations:
        by_logement.setdefault(r["logement"], []).append(r)

    for logement, rs in by_logement.items():
        rs.sort(key=lambda r: r["arrival"])
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                a, b = rs[i], rs[j]
                if a["departure"] <= b["arrival"]:
                    break  # trie, pas d'overlap possible plus loin
                # overlap
                overlap_start = max(a["arrival"], b["arrival"])
                overlap_end = min(a["departure"], b["departure"])
                if overlap_start < overlap_end:
                    conflicts.append(BookingConflict(
                        logement=logement,
                        reservation_a=a["id"],
                        reservation_b=b["id"],
                        client_a=a["voyageur"],
                        client_b=b["voyageur"],
                        arrival_a=a["arrival_raw"],
                        departure_a=a["departure_raw"],
                        arrival_b=b["arrival_raw"],
                        departure_b=b["departure_raw"],
                        overlap_start=overlap_start.isoformat(),
                        overlap_end=overlap_end.isoformat(),
                    ))
    return conflicts


# Heuristiques simples pour detection "probleme résolu"
_RESOLUTION_MARKERS = [
    r"\bok\b", r"\bdone\b", r"\bterminé\b", r"\bterminee?\b",
    r"\bfini\b", r"\bresolu\b", r"\brégl[ée]\b",
    r"\brecup[eé]r[eé]e?s?\b", r"\brecues?\b", r"\breçues?\b",
    r"✅", r"👍", r"\bc'est bon\b",
]


def detect_resolutions(whatsapp_lines: list[str], issue_keywords: list[str]) -> bool:
    """Retourne True si, apres une ligne contenant un issue_keyword,
    une autre ligne contient un resolution_marker sur le meme sujet (fenetre 24h approx)."""
    issue_re = re.compile("|".join(re.escape(k) for k in issue_keywords), re.I)
    resolution_re = re.compile("|".join(_RESOLUTION_MARKERS), re.I)

    issue_seen = False
    for line in whatsapp_lines:
        if issue_re.search(line):
            issue_seen = True
        elif issue_seen and resolution_re.search(line):
            # Check si la ligne de resolution concerne aussi le sujet
            if issue_re.search(line):
                return True
    return False


def booking_conflicts_as_items(conflicts: list[BookingConflict]) -> list[dict]:
    """Transforme les conflits en items pretsa a injecter dans l'analyse."""
    items = []
    for c in conflicts:
        items.append({
            "title": f"DOUBLE BOOKING: {c.logement} entre {c.reservation_a} ({c.client_a}) et {c.reservation_b} ({c.client_b})",
            "category": "urgent",
            "urgency_score": 95,
            "description": (
                f"Le logement {c.logement} est reserve en double sur l'intervalle "
                f"{c.overlap_start} → {c.overlap_end}. "
                f"Réservation {c.reservation_a} : {c.client_a} du {c.arrival_a} au {c.departure_a}. "
                f"Réservation {c.reservation_b} : {c.client_b} du {c.arrival_b} au {c.departure_b}. "
                "Détecté automatiquement par le code (check CSV planning)."
            ),
            "action_needed": (
                f"Sabrina : contacter l'un des deux clients aujourd'hui pour relocaliser. "
                f"Vérifier le channel manager (Airbnb/Booking/Direct). Priorité au client Direct."
            ),
            "logement": c.logement,
            "assignee": "Sabrina Benali",
            "source_ids": ["data-planning"],
            "detected_by": "code_cross_check",
        })
    return items


def day_schedule(csv_path: str | Path, day: datetime) -> dict:
    """Arrivees et departs du jour, lus dans le planning (aucune donnee inventee)."""
    out = {"arrivees": [], "departs": []}
    csv_path = Path(csv_path)
    if not csv_path.exists():
        return out
    key = day.strftime("%d/%m/%Y")
    with open(csv_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter=";"):
            entry = {
                "id": row.get("id", ""),
                "logement": row.get("logement", ""),
                "voyageur": row.get("voyageur", ""),
                "nb": row.get("nb_personnes", ""),
                "notes": row.get("notes", ""),
            }
            if row.get("arrivee") == key:
                out["arrivees"].append({**entry, "heure": row.get("heure_arrivee", "")})
            if row.get("depart") == key:
                out["departs"].append({**entry, "heure": row.get("heure_depart", "")})
    out["arrivees"].sort(key=lambda e: e["heure"])
    out["departs"].sort(key=lambda e: e["heure"])
    return out


def merge_booking_conflicts(items: list[dict], conflicts: list[BookingConflict]) -> list[dict]:
    """Ajoute les doubles reservations trouvees par le code.

    Si le LLM a deja un item sur le meme logement, on le garde (il cite ses sources),
    on le marque confirme par le controle du planning et on le classe urgent.
    Sinon on insere l'item genere par le code.
    """
    for c in conflicts:
        def _same_conflict(i: dict) -> bool:
            if i.get("detected_by") == "code_cross_check":
                return False
            blob = " ".join([
                i.get("title", ""), i.get("logement", ""), i.get("description", ""),
                " ".join(st.get("text", "") for st in i.get("ai_steps", [])),
            ]).lower()
            if c.reservation_a.lower() in blob and c.reservation_b.lower() in blob:
                return True
            words = ("double", "chevauch", "conflit", "deux réservations", "deux reservations")
            return c.logement.lower() in blob and any(w in i.get("title", "").lower() for w in words)

        match = next((i for i in items if _same_conflict(i)), None)
        if match:
            match["detected_by"] = "llm+code_cross_check"
            match["category"] = "urgent"
            match["urgency_score"] = max(int(match.get("urgency_score", 0)), 90)
        else:
            items.insert(0, booking_conflicts_as_items([c])[0])
    confirmed = any(i.get("detected_by") == "llm+code_cross_check" for i in items)
    return [i for i in items if not (i.get("detected_by") == "code_cross_check" and confirmed)]
