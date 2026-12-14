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


def enrich_items_with_status(items: list[dict], db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Ajoute item_hash et status a chaque item avant rendu."""
    for item in items:
        item["item_hash"] = item_hash(item["title"], item["category"])
    hashes = [i["item_hash"] for i in items]
    status_map = get_status(hashes, db_path)
    for item in items:
        st = status_map.get(item["item_hash"])
        item["state"] = st["state"] if st else "open"
        item["done_at"] = st["done_at"] if st else None
    return items
