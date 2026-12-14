"""Rendu HTML du dashboard via Jinja2."""

import base64
from pathlib import Path
from datetime import datetime
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .forecast import compute_forecast, compute_perspective
from .mcp_connectors import connector_summary


_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_FAVICON_CACHE: dict[str, str] = {}


from .validation import mask_access_codes


def source_view(obs: dict, item: dict | None = None) -> dict:
    """Met une source en forme pour l'affichage : auteur, date lisible, texte utile, sans bruit technique."""
    import re
    from .normalization import _parse_any_timestamp

    kind = obs.get("source_type") or "inconnu"
    dt = _parse_any_timestamp(obs.get("timestamp"))
    when = f"{dt.day:02d}/{dt.month:02d} à {dt:%Hh%M}" if dt else ""
    if dt and kind in {"image", "pdf"} and dt.hour == 0 and dt.minute == 0:
        when = f"{dt.day:02d}/{dt.month:02d}"
    sender = (obs.get("sender") or "").strip()
    email = ""
    m = re.match(r"^(.*?)\s*<([^>]+)>$", sender)
    if m:
        sender, email = m.group(1).strip() or m.group(2), m.group(2)
    text = mask_access_codes(obs.get("text") or "").replace("[IMAGE DECRITE] ", "").replace("[VOCAL TRANSCRIT] ", "").strip()
    file_name = (obs.get("source_file") or "").split("/")[-1].split("#")[0]
    chat = ""
    if kind == "whatsapp":
        folder = (obs.get("source_file") or "").split("/")[0]
        chat = re.sub(r"^(WhatsApp Chat - |Discussion WhatsApp avec )", "", folder).replace(".txt", "").strip()
        if chat.startswith("_chat") or chat == "WhatsApp":
            chat = "Discussion privée"
    attachments = re.findall(r"\[PIECE JOINTE PDF: ([^\]]+)\]", text)
    if attachments:
        text = text.split("[PIECE JOINTE PDF:")[0].strip()
    rows = []
    if kind == "data":
        # Planning : seulement les lignes qui concernent la tache (reservations ou logement cites).
        blob = " ".join(str(item.get(k, "")) for k in ("title", "description", "action_needed", "logement")) if item else ""
        blob += " " + " ".join(st.get("text", "") for st in (item or {}).get("steps", []))
        ids = set(re.findall(r"R\d{4}", blob))
        logement = ((item or {}).get("logement") or "").lower()
        for line in text.splitlines()[2:]:
            cols = line.split(";")
            if len(cols) < 9:
                continue
            if cols[0] in ids or (not ids and logement and cols[1].lower() in logement):
                rows.append({"id": cols[0], "logement": cols[1], "voyageur": cols[2], "nb": cols[3],
                             "arrivee": f"{cols[4][:5]} {cols[5]}", "depart": f"{cols[6][:5]} {cols[7]}", "canal": cols[8]})
        rows = rows[:5]
        text = "" if rows else "Planning des réservations (aucune ligne précise citée)."
    if kind == "pdf":
        text = re.sub(r"^\[PDF\]\s*|--- Page \d+ ---\s*", "", text)
    limit = 2000 if kind == "audio" else 420
    return {
        "kind": kind, "when": when, "sender": sender, "email": email, "subject": obs.get("subject") or "",
        "text": text[:limit] + ("…" if len(text) > limit else ""), "file": file_name, "chat": chat,
        "attachments": attachments, "rows": rows,
        "media": kind in {"image", "audio", "pdf"},
    }


def _app_css() -> str:
    """Feuille de style compilee (static/app.css), integree a la page : aucun calcul de style dans le navigateur."""
    path = _STATIC_DIR / "app.css"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _data_uri(filename: str, mime: str) -> str:
    """Encode un fichier static en data URI. Resultat cache en memoire."""
    if filename in _FAVICON_CACHE:
        return _FAVICON_CACHE[filename]
    path = _STATIC_DIR / filename
    if not path.exists():
        _FAVICON_CACHE[filename] = ""
        return ""
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    uri = f"data:{mime};base64,{data}"
    _FAVICON_CACHE[filename] = uri
    return uri


CATEGORY_META = {
    "urgent": {"label": "À traiter maintenant", "color": "urgent", "order": 0},
    "action_jour": {"label": "Actions du jour", "color": "action", "order": 1},
    "suivi": {"label": "À suivre", "color": "suivi", "order": 2},
    "info": {"label": "Infos", "color": "info", "order": 3},
}


_JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
         "septembre", "octobre", "novembre", "décembre"]


def _format_as_of(as_of: str | None) -> str:
    try:
        dt = datetime.fromisoformat(as_of) if as_of else datetime.now()
    except ValueError:
        dt = datetime.now()
    return f"{_JOURS[dt.weekday()]} {dt.day} {_MOIS[dt.month - 1]} {dt.year} · {dt:%Hh%M}"


def _format_short(iso: str | None) -> str:
    try:
        dt = datetime.fromisoformat(iso)
        return f"{dt.day:02d}/{dt.month:02d} à {dt:%Hh%M}"
    except (TypeError, ValueError):
        return ""


def _deadline_key(deadline: str) -> tuple:
    """Tri chronologique d'une echeance 'JJ/MM' ou 'JJ/MM HHhMM' (sans heure = fin de journee)."""
    import re
    m = re.match(r"(\d{1,2})/(\d{1,2})(?:\s+(\d{1,2})h(\d{2})?)?", deadline or "")
    if not m:
        return (99, 99, 99, 99)
    day, month, hour, minute = m.groups()
    return (int(month), int(day), int(hour) if hour else 23, int(minute) if minute else 59)


def group_items(items: list[dict]) -> list[dict]:
    buckets: dict[str, list[dict]] = {k: [] for k in CATEGORY_META.keys()}
    for item in items:
        cat = item.get("category", "info")
        buckets.setdefault(cat, []).append(item)
    for cat in buckets:
        buckets[cat].sort(key=lambda x: x.get("urgency_score", 0), reverse=True)
    sections = []
    for cat, meta in sorted(CATEGORY_META.items(), key=lambda kv: kv[1]["order"]):
        if not buckets.get(cat):
            continue
        sections.append({
            "key": cat,
            "label": meta["label"],
            "color": meta["color"],
            "rows": buckets[cat],
        })
    return sections


def render_dashboard(
    analysis_result: dict,
    observations_index: dict,
    output_path: str | Path,
    template_dir: str | Path = "templates",
    embed_sources: bool = True,
    return_context: bool = False,
):
    """Rend la page. embed_sources=False : les sources sont chargees a la demande par l'API (page servie).
    return_context=True : renvoie les donnees de la page sans produire de HTML (API JSON)."""
    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("dashboard.html")

    items = analysis_result.get("items", [])
    sections = group_items(items)

    for section in sections:
        for item in section["rows"]:
            item["source_details"] = [
                observations_index.get(sid, {"source_file": sid, "source_type": "unknown", "text": ""})
                for sid in item.get("source_ids", [])
            ]
            # Les codes d'acces cites dans les messages sont masques aussi dans les sources affichees.
            item["source_details"] = [{**o, "text": mask_access_codes(o.get("text") or "")} for o in item["source_details"]]
            item["steps"] = item.get("steps") or []
            item["sources_view"] = [source_view(o, item) for o in item["source_details"]]

    # Demandes restees sans reponse (requete SQL, sans IA) -> candidats a la relance.
    pending = []
    history = {}
    history_done = []
    try:
        from .db import get_history
        from .queries import pending_requests
        since = (analysis_result.get("window") or {}).get("since")
        if since:
            pending = pending_requests(since)
            from .queries import done_reports
            history_done = done_reports(since)
            # Une declaration de l'equipe est "finie, en revue" tant que Sabrina ne l'a pas validee.
            from .db import get_status
            states = get_status([d["obs_id"] for d in history_done])
            for d in history_done:
                d["state"] = (states.get(d["obs_id"]) or {}).get("state") or "pending_validation"
                if d["state"] not in {"pending_validation", "done"}:
                    d["state"] = "pending_validation"
        history = get_history()
        from .queries import lexicon, team
        history["lexicon"] = lexicon()
        history["team"] = team()
    except Exception:
        pass
    # Fiche par equipier : ses taches, ses sous-taches, ce qu'on attend de lui, ce qu'il a declare fait.
    for member in history.get("team", []) if history else []:
        first = member["name"].split(" ")[0]
        member["first"] = first
        member["tasks"] = []
        for i in items:
            mine = [st for st in i.get("steps", []) if st.get("owner", "").strip() == first]
            if mine or first in (i.get("assignee") or ""):
                member["tasks"].append({
                    "hash": i.get("item_hash", ""), "title": i.get("title", ""), "category": i.get("category"),
                    "deadline": i.get("deadline", ""), "state": i.get("state", "open"),
                    "steps": [{"text": st["text"], "done": st.get("done", False)} for st in mine],
                })
        member["pending"] = [r for r in pending if r["to"] == member["name"]]
        member["done"] = [d for d in history_done if d["who"] == member["name"]]

    for req in pending:
        req["task_hash"] = next(
            (i.get("item_hash", "") for i in items if set(req["obs_ids"]) & set(i.get("source_ids", []))), ""
        )
    for item in items:
        item["pending"] = [r for r in pending if r["task_hash"] and r["task_hash"] == item.get("item_hash")]

    # Donnees minimales envoyees au navigateur pour chaque tache (les sources restent cote serveur).
    for item in items:
        item["client"] = {k: item.get(k) for k in (
            "item_hash", "task_id", "title", "category", "urgency_score", "description",
            "action_needed", "logement", "assignee", "source_ids", "deadline")}

    # Fenetre 48h : une tache est "recente" si au moins une de ses sources est dans la fenetre prioritaire.
    for item in items:
        srcs = [observations_index.get(sid) or {} for sid in item.get("source_ids", [])]
        item["recent_sources"] = sum(1 for o in srcs if (o.get("meta") or {}).get("window") != "contexte")
        item["in_window"] = item["recent_sources"] > 0 or not srcs
        # Date du dernier message lie a la tache : sert au filtre de periode (tout, 48 h, intervalle).
        item["last_date"] = max((str(o.get("timestamp") or "")[:10] for o in srcs), default="")
    # Donnees de demonstration (meteo, PMS, connecteurs) volontairement non affichees :
    # la page ne montre que ce qui vient de l'export.
    forecast = None
    perspective = None
    connectors = None
    resolved_items = [i for i in items if i.get("resolved")]
    deadlines = sorted(
        [i for i in items if i.get("deadline") and not i.get("resolved")],
        key=lambda i: _deadline_key(i["deadline"]),
    )

    security_report = analysis_result.get("security_report") or {}
    cross_check = analysis_result.get("cross_check_report") or {}
    try:
        from .queries import exposed_codes
        codes = exposed_codes()
    except Exception:
        codes = []
    for c in codes:
        c["when"] = _format_short(c["ts"])
    code_hash = next((i.get("item_hash", "") for i in items if "code" in i.get("title", "").lower() and "inconnu" not in i.get("title", "").lower()), "")

    # Ce que la personne connectee doit faire elle-meme, du plus urgent au moins urgent.
    me = "Sabrina"
    my_actions = []
    for i in sorted(items, key=lambda x: x.get("urgency_score", 0), reverse=True):
        if i.get("state") == "done":
            continue
        for idx, st in enumerate(i.get("steps", [])):
            if st.get("owner", "").strip() == me and not st.get("done"):
                my_actions.append({"hash": i.get("item_hash", ""), "index": idx, "text": st["text"],
                                   "task": i.get("title", ""), "category": i.get("category"),
                                   "deadline": i.get("deadline", "")})
    waiting_me = [r for r in pending if r["to"].startswith(me)]

    context = dict(
        me=me,
        my_actions=my_actions,
        waiting_me=waiting_me,
        exposed_codes=codes,
        suspect_steps=next((len([st for st in i.get("steps", []) if not st.get("done")]) for i in items if "inconnu" in i.get("title", "").lower() or "suspect" in i.get("title", "").lower()), 0),
        code_hash=code_hash,
        embed_sources=embed_sources,
        briefing=analysis_result.get("briefing", ""),
        headlines=analysis_result.get("headlines") or [],
        window=analysis_result.get("window") or {},
        pending=pending,
        done_reports=history_done,
        data_until=_format_short(analysis_result.get("data_until")),
        history=history,
        run=analysis_result.get("run") or {},
        conflict_hash=next((i.get("item_hash", "") for i in items if "code_cross_check" in (i.get("detected_by") or "")), ""),
        suspect_hash=next((i.get("item_hash", "") for i in items if "suspect" in i.get("title", "").lower() or "inconnu" in i.get("title", "").lower()), ""),
        people=sorted({st.get("owner", "").strip() for i in items for st in i.get("steps", []) if st.get("owner", "").strip()}
                      | {p.strip().split(" ")[0] for i in items for p in (i.get("assignee") or "").split("/") if p.strip()}),
        in_window_count=sum(1 for i in items if i.get("in_window")),
        sections=sections,
        total_items=len(items),
        generated_at=_format_as_of(analysis_result.get("as_of")),
        forecast=forecast,
        perspective=perspective,
        connectors=connectors,
        security_report=security_report,
        cross_check=cross_check,
        day=analysis_result.get("day") or {},
        resolved_items=resolved_items,
        deadlines=deadlines,
        app_css=_app_css(),
        app_js=(_STATIC_DIR / "app.js").read_text(encoding="utf-8") if (_STATIC_DIR / "app.js").exists() else "",
        favicon_ico=_data_uri("favicon.ico", "image/x-icon"),
        favicon_32=_data_uri("favicon-32x32.png", "image/png"),
        apple_icon=_data_uri("greg-icon.png", "image/png"),
    )
    if return_context:
        return context
    html = template.render(**context)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path
