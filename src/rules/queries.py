"""Ce qui se calcule par requete ne passe pas par l'IA.

Les observations sont historisees dans SQLite (table `observation`). Ce module repond a des
questions factuelles par requete : qui attend une reponse depuis quand, donc qui relancer.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from src.store.db import DEFAULT_DB_PATH, enrich_items_with_status, init_db


def pending_requests(since_iso: str, db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Questions posees dans un groupe WhatsApp a une personne nommee, restees sans reponse.

    Regle : un message contient "?" et le prenom d'un membre du meme groupe ; ce membre n'a
    rien ecrit dans ce groupe apres le message. On garde la demande la plus ancienne par
    couple (demandeur, destinataire) et on compte les rappels deja faits.
    """
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        members = conn.execute(
            "SELECT source_file, sender, MAX(ts) AS last_ts FROM observation "
            "WHERE source_type = 'whatsapp' AND sender IS NOT NULL AND sender NOT LIKE '+%' "
            "GROUP BY source_file, sender"
        ).fetchall()
        by_chat: dict[str, dict[str, tuple[str, str]]] = {}
        for m in members:
            first = (m["sender"] or "").split(" ")[0]
            if len(first) >= 3:
                by_chat.setdefault(m["source_file"], {})[first.lower()] = (m["sender"], m["last_ts"])

        questions = conn.execute(
            "SELECT obs_id, source_file, sender, ts, text FROM observation "
            "WHERE source_type = 'whatsapp' AND ts >= ? AND text LIKE '%?%' ORDER BY ts",
            (since_iso,),
        ).fetchall()
    finally:
        conn.close()

    pending: dict[tuple[str, str, str], dict] = {}
    for q in questions:
        text_low = (q["text"] or "").lower()
        for first, (full_name, last_ts) in by_chat.get(q["source_file"], {}).items():
            if full_name == q["sender"] or first not in text_low.replace(",", " ").replace("?", " ").split():
                continue
            status = "sans réponse"
            if last_ts and last_ts > q["ts"]:
                # La personne a ecrit apres la question : la demande reste ouverte seulement
                # si sa reponse dit qu'elle ne peut pas ("je peux pas, je suis occupe").
                c2 = sqlite3.connect(str(db_path))
                try:
                    replies = [r[0] for r in c2.execute(
                        "SELECT text FROM observation WHERE source_file = ? AND sender = ? AND ts > ? ORDER BY ts LIMIT 3",
                        (q["source_file"], full_name, q["ts"]),
                    )]
                finally:
                    c2.close()
                if not replies or classify_reply(replies[0]) != "indisponible":
                    continue
                status = "a répondu qu'il n'est pas disponible"
            key = (q["sender"], full_name, (q["text"] or "")[:60])
            if any(k[0] == q["sender"] and k[1] == full_name and e["since"] == q["ts"] for k, e in pending.items()):
                continue  # meme message present dans deux exports
            entry = pending.setdefault(key, {
                "to": full_name, "by": q["sender"], "since": q["ts"], "text": q["text"],
                "obs_ids": [], "count": 0, "chat": q["source_file"].split("/")[0], "status": status,
            })
            entry["obs_ids"].append(q["obs_id"])
            entry["count"] += 1
    return sorted(pending.values(), key=lambda e: e["since"])


import re

_SMALL_TALK = re.compile(
    r"^\W*(bonjour|bonsoir|salut|hello|good (morning|evening|night)|merci|thanks|thank you|"
    r"bon app[eé]tit|bonne (journ[eé]e|soir[eé]e|nuit)|bon courage|bon week-?end)"
    r"(\s+(à|a|to)?\s*(tous|toutes|tout le monde|everyone|all|l'[eé]quipe))?"
    r"(\s+pour aujourd'hui)?[\s\W]*$",
    re.I,
)


def is_small_talk(text: str) -> bool:
    """Salutation ou remerciement sans contenu : ne merite ni tache ni appel IA.

    Volontairement etroit : un "ok" ou un pouce peut valoir validation, on ne l'ecarte pas.
    """
    text = (text or "").strip()
    return bool(text) and len(text) <= 60 and "?" not in text and bool(_SMALL_TALK.match(text))


# --- Reponses courtes : classees par regles, sans IA -------------------------------------

_REPLY_RULES = [
    ("indisponible", re.compile(r"\b(je (ne )?peux pas|j'peux pas|pas dispo|indisponible|(?:suis|est|encore|trop)\s+(?:encore\s+)?occup[ée]e?|d[ée]bord[ée]e?|"
                                r"pas le temps|je suis off|en cong[ée]s?|can'?t|busy)\b", re.I)),
    ("fait", re.compile(r"(\b(done|fait|faite|fini|finie|termin[ée]e?|r[ée]gl[ée]e?|c'est bon|c bon|"
                        r"r[ée]cup[ée]r[ée]e?s?|envoy[ée]e?|pay[ée]e?|install[ée]e?s?|revenu|tout ok)\b|✅|\S\s+ok\W*$)", re.I)),
    ("en_cours", re.compile(r"\b(en cours|je m'en occupe|je m en occupe|je g[èe]re|j'y vais|j y vais|"
                            r"je regarde|on it|je fais [çc]a|je le fais)\b", re.I)),
    ("bien_recu", re.compile(r"(\b(ok|okay|d'?accord|dacodac|dac|[çc]a marche|bien re[çc]u|not[ée]|entendu|"
                             r"pas de souci|fais voir|fait voir|donne|vu)\b|👍)", re.I)),
]

_NEGATED = re.compile(
    r"\b(pas|plus|jamais|rien|aucun|not|n't)\b(\s+\w+){0,2}\s+"
    r"(fait|faite|fini|finie|termin|r[ée]gl|pay|re[çc]u|install|r[ée]cup|done|bon|ok)", re.I)

REPLY_LABELS = {"fait": "fait", "en_cours": "en cours", "indisponible": "indisponible", "bien_recu": "bien reçu"}


def classify_reply(text: str) -> str | None:
    """Classe une reponse courte : fait, en_cours, indisponible, bien_recu. None si ce n'en est pas une.

    L'ordre compte : "je peux pas le faire" est une indisponibilite, pas un "fait".
    Seuls les messages courts sont classes ; un long message part a l'analyse.
    """
    text = (text or "").strip()
    if not text or len(text) > 90 or "?" in text:
        return None
    if _NEGATED.search(text):
        return None  # "pas encore fait", "pas fini" : surtout pas "fait" ; le message part a l'analyse
    for label, pattern in _REPLY_RULES:
        if pattern.search(text):
            return label
    # Expressions apprises : reperees par l'IA lors d'une analyse, puis rangees dans le lexique.
    low = text.lower()
    for kind, value in learned_expressions():
        if value and value in low:
            return kind.replace("expression_", "")
    return None


_LEXICON_KINDS = {"personne", "logement", "prestataire", "expression_fait", "expression_en_cours",
                  "expression_indisponible", "expression_bien_recu"}

_LEXICON_SCHEMA = """
CREATE TABLE IF NOT EXISTS lexicon (
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    detail TEXT,
    first_run_id INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (kind, value)
);
"""


def _clean_expression(value: str) -> str:
    """Minuscules, sans emoji ni ponctuation de fin."""
    return re.sub(r"[^\w\s'’-]", "", (value or "").lower()).strip()


def _expression_ok(value: str) -> bool:
    """Garde-fous contre les malentendus : une expression apprise doit etre courte et generique.

    Refuse : question, negation, plus de deux mots (souvent une phrase avec un nom propre),
    chiffres, et mots seuls trop ambigus ("ok", "oui").
    """
    if not (3 <= len(value) <= 30) or "?" in value or re.search(r"\d", value):
        return False
    if _NEGATED.search(value) or re.search(r"\b(pas|non|ne|jamais|not)\b", value):
        return False
    return len(value.split()) <= 2 and value not in {"oui", "non", "yes", "merci"}


def prune_lexicon(db_path: Path = DEFAULT_DB_PATH) -> int:
    """Retire du lexique les expressions qui ne passent plus les garde-fous."""
    conn = _lexicon_conn(db_path)
    try:
        rows = conn.execute("SELECT kind, value FROM lexicon WHERE kind LIKE 'expression_%'").fetchall()
        bad = [(k, v) for k, v in rows if not _expression_ok(_clean_expression(v)) or _clean_expression(v) != v]
        conn.executemany("DELETE FROM lexicon WHERE kind = ? AND value = ?", bad)
        conn.commit()
        return len(bad)
    finally:
        conn.close()


def _lexicon_conn(db_path: Path) -> sqlite3.Connection:
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_LEXICON_SCHEMA)
    return conn


def learn(entries: list[dict], run_id: int | None = None, db_path: Path = DEFAULT_DB_PATH) -> int:
    """Range dans le lexique ce que l'IA a identifie (personnes, logements, prestataires, expressions).

    Ce qui est deja connu n'est pas reecrit. Les expressions servent ensuite a classify_reply,
    donc la meme tournure n'a plus besoin de l'IA.
    """
    conn = _lexicon_conn(db_path)
    added = 0
    try:
        for e in entries or []:
            kind = str(e.get("kind", "")).strip().lower()
            value = str(e.get("value", "")).strip()
            if kind not in _LEXICON_KINDS or not (2 <= len(value) <= 60):
                continue
            if kind.startswith("expression_"):
                if "?" in value:
                    continue  # une question n'est jamais une expression de fin de tache
                value = _clean_expression(value)
                if not _expression_ok(value):
                    continue
                other = conn.execute(
                    "SELECT 1 FROM lexicon WHERE value = ? AND kind != ? AND kind LIKE 'expression_%'", (value, kind)
                ).fetchone()
                if other:
                    continue
            cur = conn.execute(
                "INSERT OR IGNORE INTO lexicon (kind, value, detail, first_run_id) VALUES (?, ?, ?, ?)",
                (kind, value, str(e.get("detail", ""))[:120], run_id),
            )
            added += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return added


def lexicon(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    conn = _lexicon_conn(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT kind, value, detail, first_run_id FROM lexicon ORDER BY kind, value")]
    finally:
        conn.close()


def learned_expressions(db_path: Path = DEFAULT_DB_PATH) -> list[tuple[str, str]]:
    try:
        return [(e["kind"], e["value"]) for e in lexicon(db_path) if e["kind"].startswith("expression_")]
    except Exception:
        return []


# --- Absences annoncees dans les messages -------------------------------------------------

_OFF_DAY = re.compile(r"\b(?:serai|suis|sera)\s+off\s+(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)?\s*(\d{1,2})(?:/(\d{1,2}))?", re.I)
_LEAVE = re.compile(r"cong[ée]s?\s+du\s+(\d{1,2})/(\d{1,2})\s+au\s+(\d{1,2})/(\d{1,2})", re.I)


def absences(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Absences declarees par les personnes elles-memes ("je serai off vendredi 11", "conges du 21/12 au 03/01")."""
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT obs_id, sender, ts, text FROM observation WHERE source_type = 'whatsapp' "
            "AND (text LIKE '%off %' OR text LIKE '%cong%') AND sender IS NOT NULL ORDER BY ts"
        ).fetchall()
    finally:
        conn.close()
    out: dict[tuple, dict] = {}
    for r in rows:
        month = (r["ts"] or "0000-00")[5:7]
        text = r["text"] or ""
        if not re.search(r"\b(je|j')", text, re.I):
            continue  # on ne retient que ce que la personne dit d'elle-meme
        for m in _OFF_DAY.finditer(text):
            day, mon = m.group(1), m.group(2) or month
            label = f"{int(day):02d}/{int(mon):02d}"
            out[(r["sender"], label, label)] = {"person": r["sender"], "from": label, "to": label, "kind": "off", "obs_id": r["obs_id"]}
        for m in _LEAVE.finditer(text):
            d1, m1, d2, m2 = (int(x) for x in m.groups())
            a, b = f"{d1:02d}/{m1:02d}", f"{d2:02d}/{m2:02d}"
            out[(r["sender"], a, b)] = {"person": r["sender"], "from": a, "to": b, "kind": "congés", "obs_id": r["obs_id"]}
    return list(out.values())


def team(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Membres vus dans les groupes WhatsApp, avec leur activite et leurs absences annoncees."""
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT sender, COUNT(*) AS n, MAX(ts) AS last_ts FROM observation "
            "WHERE source_type = 'whatsapp' AND sender IS NOT NULL AND sender NOT LIKE '+%' "
            "AND source_file LIKE '%quipe Terrain%' GROUP BY sender ORDER BY n DESC"
        ).fetchall()
    finally:
        conn.close()
    off = absences(db_path)
    return [{
        "name": r["sender"], "messages": r["n"], "last_ts": r["last_ts"],
        "absences": [a for a in off if a["person"] == r["sender"]],
    } for r in rows if " " in (r["sender"] or "") and "quipe" not in r["sender"]]


def done_reports(since_iso: str, db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Ce que l'equipe a declare fait dans les groupes ("Prado termine", "ils sont installes", "c'est bon").

    Requete sur les messages de la fenetre, classes par les regles de classify_reply.
    """
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT obs_id, sender, ts, text FROM observation WHERE source_type = 'whatsapp' "
            "AND ts >= ? AND sender IS NOT NULL AND sender NOT LIKE '+%' ORDER BY ts DESC",
            (since_iso,),
        ).fetchall()
    finally:
        conn.close()
    out, seen = [], set()
    for r in rows:
        text = (r["text"] or "").strip()
        if text.startswith("<") or "pièce jointe" in text or (r["sender"], r["ts"], text) in seen:
            continue
        if len(text.split()) >= 2 and classify_reply(text) == "fait":
            seen.add((r["sender"], r["ts"], text))
            out.append({"who": r["sender"], "ts": r["ts"], "text": text, "obs_id": r["obs_id"]})
    return out


_CODE_WRITTEN = re.compile(r"\bcodes?\b[^.?!\n]{0,40}?\b(\d{4,6}[A-Z]?)\b", re.I)
_CODE_REPLY = re.compile(r"^\s*(oui|ouais|yes|c'est)?\s*(\d{4,6}[A-Z]?)\s*$", re.I)
_CODE_SUBJECT = re.compile(r"\bcodes?\s+(?:de\s+la\s+|du\s+|de\s+l'|d'|des\s+)?((?:bo[iî]te|local|porte|digicode|wifi)[\w' ]{0,24}?)(?=\s+(?:c'est|est|à|a)\b|\s*[:?]|$)", re.I)


def exposed_codes(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Codes d'acces ecrits en clair dans une discussion (regle, sans IA). Le code lui-meme n'est jamais renvoye."""
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT obs_id, sender, ts, text, source_file FROM observation WHERE source_type = 'whatsapp' "
            "AND (text LIKE '%code%' OR length(text) <= 12) ORDER BY ts"
        ).fetchall()
    finally:
        conn.close()
    out: dict[tuple, dict] = {}
    for r in rows:
        text = r["text"] or ""
        m = _CODE_WRITTEN.search(text)
        if not m:
            continue
        subject = _CODE_SUBJECT.search(text)
        what = re.sub(r"\s+", " ", subject.group(1)).strip() if subject else "accès"
        chat = (r["source_file"] or "").split("/")[0]
        group = "Équipe" in chat or "Terrain" in chat or chat == "WhatsApp"
        key = (r["sender"], r["ts"])  # un meme message exporte dans deux discussions ne compte qu'une fois
        prev = out.get(key)
        if prev and (prev["in_group"] or not group):
            continue
        out[key] = {"what": what, "who": r["sender"], "ts": r["ts"], "obs_id": r["obs_id"], "in_group": group}
    return sorted(out.values(), key=lambda e: e["ts"], reverse=True)


def apply_security_rules(items: list[dict], db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Actions de securite deduites par regle (sans IA), ajoutees aux taches existantes.

    - Message suspect d'un numero inconnu : a traiter aujourd'hui, avec ce que les messages permettent d'affirmer
      (date d'arrivee dans le groupe, codes ecrits ou non depuis).
    - Codes ecrits en clair : une sous-tache "changer le code" par code releve, s'il n'est pas deja couvert.
    """
    codes = exposed_codes(db_path)
    suspect = next((i for i in items if "suspect" in (i.get("title") or "").lower()), None)
    if suspect is not None and not suspect.get("security_rules_applied"):
        init_db(db_path)
        conn = sqlite3.connect(str(db_path))
        try:
            row = conn.execute(
                "SELECT ts FROM observation WHERE source_type = 'whatsapp' AND text LIKE '%a ajouté +%' ORDER BY ts DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()
        joined = row[0] if row else ""
        since_join = [c for c in codes if joined and c["ts"] >= joined]
        steps = [dict(st) for st in suspect.get("ai_steps") or []]
        steps.append({"owner": "Sabrina", "rule": True,
                      "text": "Demande à l'équipe si quelqu'un lui a répondu en privé ; si oui, change les codes donnés."})
        suspect["ai_steps"] = steps
        suspect["security_rules_applied"] = True
        suspect["title"] = "Numéro inconnu dans le groupe : le retirer aujourd'hui"
        if suspect.get("category") in {"suivi", "info"}:
            suspect["rule_category"] = "action_jour"
        suspect["urgency_score"] = max(int(suspect.get("urgency_score") or 0), 70)
        if joined:
            day = f"{joined[8:10]}/{joined[5:7]} à {joined[11:16].replace(':', 'h')}"
            suspect["security_note"] = (
                f"Ajouté au groupe le {day}. "
                + (f"{len(since_join)} code(s) écrit(s) dans le groupe depuis : à changer." if since_join
                   else "Aucun code n'a été écrit dans le groupe depuis son arrivée.")
            )
    code_task = next((i for i in items if "code" in (i.get("title") or "").lower() and i is not suspect), None)
    if code_task is not None and not code_task.get("security_rules_applied"):
        steps = [dict(st) for st in code_task.get("ai_steps") or []]
        covered = " ".join(st.get("text", "") for st in steps).lower() + " " + (code_task.get("title") or "").lower()
        for c in codes:
            if c["what"].lower() in covered:
                continue
            day = f"{c['ts'][8:10]}/{c['ts'][5:7]}"
            steps.append({"owner": "Sabrina", "rule": True,
                          "text": f"Change aussi le code {c['what']}, écrit en clair dans le groupe le {day} par {c['who'].split(' ')[0]}."})
        code_task["ai_steps"] = steps
        code_task["security_rules_applied"] = True
    return items


def prepare_items(items: list[dict], db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Taches pretes a afficher : regles de securite appliquees, puis etats et corrections lus en base."""
    try:
        apply_security_rules(items, db_path)
    except sqlite3.Error:
        pass  # les regles completent l'analyse, elles ne doivent jamais empecher l'affichage
    return enrich_items_with_status(items, db_path)


def state_from_steps(state: str, done: int, total: int) -> str | None:
    """Etat qu'une tache doit prendre d'apres ses sous-taches cochees ; None si rien ne change.

    Aucune cochee -> a traiter ; quelques-unes -> en cours ; toutes -> finie, en revue.
    Une tache close a la main n'est jamais rouverte par une case.
    """
    if total == 0 or state in {"done", "snoozed"}:
        return None
    target = "pending_validation" if done == total else ("doing" if done else "open")
    return target if target != state else None
