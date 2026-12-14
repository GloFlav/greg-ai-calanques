"""Persistence SQLite pour statut des items (done, snoozed) + historique.

Choix volontairement simple : 1 table 'item_status' qui mappe item_hash -> state.
Pas d'ORM, requetes parametrees (protection SQL injection native sqlite3).
"""

import sqlite3
import hashlib
import json
import logging
from pathlib import Path
from datetime import datetime
from contextlib import contextmanager


logger = logging.getLogger("greg.db")


DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "output" / "greg.db"


SCHEMA = """
CREATE TABLE IF NOT EXISTS item_status (
    item_hash TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('open', 'doing', 'pending_validation', 'done', 'snoozed')),
    done_at TEXT,
    snoozed_until TEXT,
    note TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS action_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_hash TEXT,
    action TEXT NOT NULL,
    payload TEXT,
    actor TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS analysis_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    as_of TEXT,
    mode TEXT NOT NULL,
    observations_total INTEGER,
    observations_new INTEGER,
    tasks INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    note TEXT
);

CREATE TABLE IF NOT EXISTS observation (
    obs_id TEXT PRIMARY KEY,
    source_type TEXT,
    source_file TEXT,
    ts TEXT,
    sender TEXT,
    subject TEXT,
    text TEXT,
    first_run_id INTEGER,
    first_seen_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_observation_ts ON observation(ts);
CREATE INDEX IF NOT EXISTS idx_observation_chat ON observation(source_file, ts);

CREATE TABLE IF NOT EXISTS task_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER,
    item_hash TEXT,
    title TEXT,
    category TEXT,
    urgency_score INTEGER,
    change TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS relance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_hash TEXT,
    recipient TEXT,
    subject TEXT,
    body TEXT,
    status TEXT NOT NULL DEFAULT 'brouillon',
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS step_done (
    item_hash TEXT NOT NULL,
    step_index INTEGER NOT NULL,
    done_by TEXT,
    done_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (item_hash, step_index)
);

CREATE TABLE IF NOT EXISTS item_override (
    item_hash TEXT PRIMARY KEY,
    category TEXT NOT NULL CHECK(category IN ('urgent', 'action_jour', 'suivi', 'info')),
    updated_by TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_item_status_state ON item_status(state);
CREATE INDEX IF NOT EXISTS idx_action_log_created ON action_log(created_at);
"""


def item_hash(title: str, category: str) -> str:
    """Hash stable d'un item base sur titre + categorie (pour persister entre reruns)."""
    normalized = f"{category.lower().strip()}|{title.lower().strip()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


@contextmanager
def _connect(db_path: Path):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path = DEFAULT_DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as conn:
        conn.executescript(SCHEMA)
    logger.info(f"DB initialisee : {db_path}")


def get_status(item_hashes: list[str], db_path: Path = DEFAULT_DB_PATH) -> dict[str, dict]:
    """Retourne le statut pour une liste de hash d'items."""
    if not item_hashes:
        return {}
    init_db(db_path)
    with _connect(db_path) as conn:
        placeholders = ",".join("?" * len(item_hashes))
        rows = conn.execute(
            f"SELECT item_hash, state, done_at, snoozed_until, note FROM item_status "
            f"WHERE item_hash IN ({placeholders})",
            item_hashes,
        ).fetchall()
        return {r["item_hash"]: dict(r) for r in rows}


def mark_done(item_hash_val: str, title: str, category: str,
              note: str | None = None, actor: str = "sabrina",
              db_path: Path = DEFAULT_DB_PATH):
    init_db(db_path)
    now = datetime.utcnow().isoformat()
    with _connect(db_path) as conn:
        conn.execute("""
            INSERT INTO item_status (item_hash, title, category, state, done_at, note, updated_at)
            VALUES (?, ?, ?, 'done', ?, ?, ?)
            ON CONFLICT(item_hash) DO UPDATE SET
              state='done', done_at=excluded.done_at, note=excluded.note, updated_at=excluded.updated_at
        """, (item_hash_val, title[:200], category, now, note, now))
        conn.execute(
            "INSERT INTO action_log (item_hash, action, payload, actor) VALUES (?, 'mark_done', ?, ?)",
            (item_hash_val, json.dumps({"note": note}, ensure_ascii=False), actor),
        )
    logger.info(f"Item marque done : {item_hash_val} ({title[:40]}) par {actor}")


def reopen(item_hash_val: str, actor: str = "sabrina", db_path: Path = DEFAULT_DB_PATH):
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE item_status SET state='open', done_at=NULL, updated_at=datetime('now') WHERE item_hash=?",
            (item_hash_val,),
        )
        conn.execute(
            "INSERT INTO action_log (item_hash, action, actor) VALUES (?, 'reopen', ?)",
            (item_hash_val, actor),
        )


def transition(item_hash_val: str, title: str, category: str, new_state: str,
               actor: str = "sabrina", db_path: Path = DEFAULT_DB_PATH):
    """Change l'etat d'un item vers n'importe quel etat autorise.
    States valides : open / doing / pending_validation / done / snoozed."""
    valid = {"open", "doing", "pending_validation", "done", "snoozed"}
    if new_state not in valid:
        raise ValueError(f"Etat invalide : {new_state}. Attendu : {valid}")
    init_db(db_path)
    now = datetime.utcnow().isoformat()
    done_at = now if new_state == "done" else None
    with _connect(db_path) as conn:
        conn.execute("""
            INSERT INTO item_status (item_hash, title, category, state, done_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(item_hash) DO UPDATE SET
              state=excluded.state, done_at=excluded.done_at, updated_at=excluded.updated_at
        """, (item_hash_val, title[:200], category, new_state, done_at, now))
        conn.execute(
            "INSERT INTO action_log (item_hash, action, payload, actor) VALUES (?, ?, ?, ?)",
            (item_hash_val, f"transition_{new_state}", json.dumps({"state": new_state}, ensure_ascii=False), actor),
        )
    logger.info(f"Item {item_hash_val} -> {new_state} par {actor}")


def snooze(item_hash_val: str, title: str, category: str, until_iso: str,
           actor: str = "sabrina", db_path: Path = DEFAULT_DB_PATH):
    init_db(db_path)
    now = datetime.utcnow().isoformat()
    with _connect(db_path) as conn:
        conn.execute("""
            INSERT INTO item_status (item_hash, title, category, state, snoozed_until, updated_at)
            VALUES (?, ?, ?, 'snoozed', ?, ?)
            ON CONFLICT(item_hash) DO UPDATE SET
              state='snoozed', snoozed_until=excluded.snoozed_until, updated_at=excluded.updated_at
        """, (item_hash_val, title[:200], category, until_iso, now))
        conn.execute(
            "INSERT INTO action_log (item_hash, action, payload, actor) VALUES (?, 'snooze', ?, ?)",
            (item_hash_val, json.dumps({"until": until_iso}), actor),
        )


def log_action(action: str, item_hash_val: str | None, payload: dict | None,
               actor: str = "sabrina", db_path: Path = DEFAULT_DB_PATH):
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO action_log (item_hash, action, payload, actor) VALUES (?, ?, ?, ?)",
            (item_hash_val, action, json.dumps(payload or {}, ensure_ascii=False), actor),
        )


def get_action_log(limit: int = 50, db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Journal d'audit : derniere actions triees du plus recent au plus ancien."""
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            "SELECT id, item_hash, action, payload, actor, created_at FROM action_log "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        rows = []
        for r in cur:
            try:
                payload = json.loads(r[3]) if r[3] else {}
            except Exception:
                payload = {}
            rows.append({
                "id": r[0],
                "item_hash": r[1],
                "action": r[2],
                "payload": payload,
                "actor": r[4],
                "created_at": r[5],
            })
        return rows


def set_category_override(item_hash_val: str, category: str, actor: str = "sabrina",
                          db_path: Path = DEFAULT_DB_PATH) -> None:
    """Correction humaine de la priorite proposee par l'IA. Persiste entre deux analyses."""
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            "INSERT INTO item_override (item_hash, category, updated_by) VALUES (?, ?, ?) "
            "ON CONFLICT(item_hash) DO UPDATE SET category=excluded.category, "
            "updated_by=excluded.updated_by, updated_at=datetime('now')",
            (item_hash_val, category, actor),
        )


def known_observation_ids(db_path: Path = DEFAULT_DB_PATH) -> set[str]:
    init_db(db_path)
    with _connect(db_path) as conn:
        return {r[0] for r in conn.execute("SELECT obs_id FROM observation")}


def start_run(mode: str, as_of: str | None, total: int, new: int,
              db_path: Path = DEFAULT_DB_PATH) -> int:
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO analysis_run (as_of, mode, observations_total, observations_new) VALUES (?, ?, ?, ?)",
            (as_of, mode, total, new),
        )
        return int(cur.lastrowid)


def finish_run(run_id: int, tasks: int, usage: dict | None = None, note: str = "",
               db_path: Path = DEFAULT_DB_PATH) -> None:
    usage = usage or {}
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE analysis_run SET tasks=?, input_tokens=?, output_tokens=?, cost_usd=?, note=? WHERE id=?",
            (tasks, usage.get("input_tokens"), usage.get("output_tokens"), usage.get("cost_usd"), note, run_id),
        )


def store_observations(observations: list[dict], run_id: int, db_path: Path = DEFAULT_DB_PATH) -> int:
    """Historise les observations. Une observation deja connue n'est pas reecrite."""
    init_db(db_path)
    added = 0
    with _connect(db_path) as conn:
        for o in observations:
            cur = conn.execute(
                "INSERT OR IGNORE INTO observation (obs_id, source_type, source_file, ts, sender, subject, text, first_run_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (o["obs_id"], o.get("source_type"), o.get("source_file"), o.get("ts"),
                 o.get("sender"), o.get("subject"), o.get("text"), run_id),
            )
            added += cur.rowcount
    return added


def record_task_history(run_id: int, items: list[dict], previous: dict[str, dict],
                        db_path: Path = DEFAULT_DB_PATH) -> dict:
    """Journalise ce que cette analyse a change : taches creees, modifiees, inchangees, disparues."""
    counts = {"creee": 0, "modifiee": 0, "inchangee": 0, "retiree": 0}
    current = {i["task_id"]: i for i in items}
    with _connect(db_path) as conn:
        for tid, item in current.items():
            old = previous.get(tid)
            if old is None:
                change = "creee"
            elif (old.get("title"), old.get("category"), old.get("urgency_score"), sorted(old.get("source_ids", []))) != (
                item.get("title"), item.get("category"), item.get("urgency_score"), sorted(item.get("source_ids", []))
            ):
                change = "modifiee"
            else:
                change = "inchangee"
            counts[change] += 1
            conn.execute(
                "INSERT INTO task_history (run_id, item_hash, title, category, urgency_score, change) VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, tid, item.get("title"), item.get("category"), item.get("urgency_score"), change),
            )
        for tid, old in previous.items():
            if tid not in current:
                counts["retiree"] += 1
                conn.execute(
                    "INSERT INTO task_history (run_id, item_hash, title, category, urgency_score, change) VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, tid, old.get("title"), old.get("category"), old.get("urgency_score"), "retiree"),
                )
    return counts


def add_relance(item_hash_val: str, recipient: str, subject: str, body: str,
                actor: str = "sabrina", db_path: Path = DEFAULT_DB_PATH) -> int:
    init_db(db_path)
    with _connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO relance (item_hash, recipient, subject, body, created_by) VALUES (?, ?, ?, ?, ?)",
            (item_hash_val, recipient, subject, body, actor),
        )
        return int(cur.lastrowid)


def get_history(limit: int = 40, db_path: Path = DEFAULT_DB_PATH) -> dict:
    """Historique complet pour la page : analyses, changements de taches, actions, relances."""
    init_db(db_path)
    with _connect(db_path) as conn:
        runs = [dict(r) for r in conn.execute(
            "SELECT id, datetime(started_at, 'localtime') AS started_at, as_of, mode, observations_total, observations_new, "
            "tasks, input_tokens, output_tokens, cost_usd, note FROM analysis_run ORDER BY id DESC LIMIT ?", (limit,))]
        changes = [dict(r) for r in conn.execute(
            "SELECT run_id, title, category, change, created_at FROM task_history "
            "WHERE change != 'inchangee' ORDER BY id DESC LIMIT ?", (limit,))]
        actions = [dict(r) for r in conn.execute(
            "SELECT a.action, a.actor, datetime(a.created_at, 'localtime') AS created_at, a.payload, "
            "(SELECT title FROM task_history t WHERE t.item_hash = a.item_hash ORDER BY t.id DESC LIMIT 1) AS title "
            "FROM action_log a ORDER BY a.id DESC LIMIT ?", (limit,))]
        relances = [dict(r) for r in conn.execute(
            "SELECT id, item_hash, recipient, subject, body, status, datetime(created_at, 'localtime') AS created_at "
            "FROM relance ORDER BY id DESC LIMIT ?", (limit,))]
        totals = dict(conn.execute(
            "SELECT (SELECT COUNT(*) FROM observation) AS observations, (SELECT COUNT(*) FROM analysis_run) AS runs"
        ).fetchone())
    return {"runs": runs, "changes": changes, "actions": actions, "relances": relances, "totals": totals}


def split_steps(action_needed: str) -> list[dict]:
    """Decoupe le champ action_needed en sous-taches {owner, text}."""
    steps = []
    for raw in (action_needed or "").split(". "):
        text = raw.strip().rstrip(".")
        if not text:
            continue
        owner = ""
        head, sep, rest = text.partition(" : ")
        if sep and len(head) < 45:
            owner, text = head, rest
        steps.append({"owner": owner, "text": text})
    return steps


def set_step(item_hash_val: str, step_index: int, done: bool, actor: str = "sabrina",
             db_path: Path = DEFAULT_DB_PATH) -> None:
    init_db(db_path)
    with _connect(db_path) as conn:
        if done:
            conn.execute(
                "INSERT OR IGNORE INTO step_done (item_hash, step_index, done_by) VALUES (?, ?, ?)",
                (item_hash_val, step_index, actor),
            )
        else:
            conn.execute(
                "DELETE FROM step_done WHERE item_hash=? AND step_index=?",
                (item_hash_val, step_index),
            )
        conn.execute(
            "INSERT INTO action_log (item_hash, action, payload, actor) VALUES (?, ?, ?, ?)",
            (item_hash_val, "step_done" if done else "step_undone",
             json.dumps({"step": step_index}), actor),
        )


def enrich_items_with_status(items: list[dict], db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Ajoute item_hash, etat et correction humaine de priorite a chaque item avant rendu.

    Le hash est calcule sur la categorie proposee par l'IA (ai_category), donc il reste
    stable quand un humain reclasse l'item.
    """
    for item in items:
        item.setdefault("ai_category", item["category"])
    try:
        from .queries import apply_security_rules
        apply_security_rules(items, db_path)
    except Exception:
        pass  # les regles de securite completent l'analyse, elles ne doivent jamais empecher l'affichage
    for item in items:
        # task_id : identifiant stable attribue a la creation, conserve d'une analyse a l'autre.
        item["item_hash"] = item.get("task_id") or item_hash(item["title"], item["ai_category"])
    hashes = [i["item_hash"] for i in items]
    status_map = get_status(hashes, db_path)
    with _connect(db_path) as conn:
        overrides = dict(conn.execute("SELECT item_hash, category FROM item_override").fetchall())
    for item in items:
        st = status_map.get(item["item_hash"])
        item["state"] = st["state"] if st else "open"
        item["done_at"] = st["done_at"] if st else None
        # Ordre de priorite : correction humaine, puis regle de securite, puis proposition de l'IA.
        item["category"] = overrides.get(item["item_hash"], item.get("rule_category") or item["ai_category"])
        item["reclassified"] = item["category"] != item["ai_category"]
    with _connect(db_path) as conn:
        done_rows = conn.execute("SELECT item_hash, step_index FROM step_done").fetchall()
    done_set = {(r[0], r[1]) for r in done_rows}
    for item in items:
        # Sous-taches structurees par l'IA (completees par les regles de securite), sinon decoupage du texte libre.
        steps = [dict(st) for st in item.get("ai_steps") or []] or split_steps(item.get("action_needed", ""))
        for idx, step in enumerate(steps):
            step["done"] = (item["item_hash"], idx) in done_set
        item["steps"] = steps
        item["steps_done"] = sum(1 for st in steps if st["done"])
    with _connect(db_path) as conn:
        rel_rows = conn.execute(
            "SELECT item_hash, COUNT(*), datetime(MAX(created_at), 'localtime') FROM relance GROUP BY item_hash"
        ).fetchall()
    rel = {r[0]: (r[1], r[2]) for r in rel_rows}
    for item in items:
        n, last = rel.get(item["item_hash"], (0, None))
        item["relances_count"], item["relance_last"] = n, last
    return items
