"""Stub Postgres pour la prod sur Cloud SQL.

En dev on garde SQLite via src/db.py (zero install, fichier local).
En prod, si DATABASE_URL est defini et commence par postgres://, on utilise ce module.

Le schema est identique. Switch transparent cote app.
"""

from __future__ import annotations

import os
from contextlib import contextmanager


def is_postgres_configured() -> bool:
    url = os.getenv("DATABASE_URL", "")
    return url.startswith(("postgres://", "postgresql://"))


@contextmanager
def connect():
    """Retourne un connecteur postgres (via psycopg) ou leve si non configure.

    Usage :
        with connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
    """
    if not is_postgres_configured():
        raise RuntimeError(
            "DATABASE_URL non defini. En dev, utilisez src/db.py (SQLite)."
        )
    try:
        import psycopg  # type: ignore
    except ImportError as e:
        raise ImportError(
            "psycopg non installe. pip install psycopg[binary] pour activer Postgres."
        ) from e

    conn = psycopg.connect(os.getenv("DATABASE_URL"))
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_POSTGRES = """
CREATE TABLE IF NOT EXISTS item_status (
    item_hash VARCHAR(32) PRIMARY KEY,
    item_title TEXT,
    category VARCHAR(20),
    state VARCHAR(20) DEFAULT 'open',
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    updated_by VARCHAR(100)
);

CREATE TABLE IF NOT EXISTS action_log (
    id BIGSERIAL PRIMARY KEY,
    item_hash VARCHAR(32),
    action VARCHAR(50),
    actor VARCHAR(100),
    metadata JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_action_log_item ON action_log(item_hash);
CREATE INDEX IF NOT EXISTS idx_action_log_created ON action_log(created_at DESC);

-- Feedback admin sur l'IA : permet de constituer un eval set
CREATE TABLE IF NOT EXISTS ai_feedback (
    id BIGSERIAL PRIMARY KEY,
    item_hash VARCHAR(32),
    item_title TEXT,
    item_category VARCHAR(20),
    feedback_type VARCHAR(50),  -- 'hallucination' | 'wrong_category' | 'missed_item' | 'good'
    actor VARCHAR(100),
    note TEXT,
    source_ids_raw TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_feedback_type ON ai_feedback(feedback_type);
"""


def init_schema():
    """Cree les tables si elles n'existent pas (idempotent)."""
    if not is_postgres_configured():
        return
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_POSTGRES)
