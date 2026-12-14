"""Tests cost tracker + DB + CSRF."""

import pytest
from pathlib import Path

from src.cost import anthropic_cost, whisper_cost, CostTracker
from src.db import item_hash, mark_done, reopen, get_status, enrich_items_with_status, init_db
from src.csrf import new_token


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    db = tmp_path / "test.db"
    monkeypatch.setattr("src.db.DEFAULT_DB_PATH", db)
    init_db(db)
    return db


def test_cost_sonnet():
    cost = anthropic_cost("claude-sonnet-5-5", 1000, 500)
    assert cost > 0
    assert cost < 1.0


def test_cost_cache_discount():
    normal = anthropic_cost("claude-sonnet-5-5", 10000, 0)
    with_cache_read = anthropic_cost("claude-sonnet-5-5", 0, 0, cache_read_tokens=10000)
    assert with_cache_read < normal * 0.2


def test_cost_whisper():
    assert whisper_cost(60) > 0


def test_cost_tracker():
    t = CostTracker()
    t.record("anthropic", 0.05)
    t.record("groq", 0.001)
    t.record("anthropic", 0.03)
    s = t.summary()
    assert s["calls"] == 3
    assert s["total_usd"] == round(0.081, 4)
    assert s["by_service"]["anthropic"] == 0.08


def test_item_hash_stable():
    h1 = item_hash("Titre", "urgent")
    h2 = item_hash("Titre", "urgent")
    assert h1 == h2
    assert item_hash("Titre", "info") != h1


def test_item_hash_case_insensitive_normalized():
    assert item_hash("Mon Titre  ", "URGENT") == item_hash("mon titre", "urgent")


def test_mark_done_and_get_status(tmp_db):
    h = item_hash("Fuite salle de bain", "urgent")
    mark_done(h, "Fuite salle de bain", "urgent", note="Repare 10h30", db_path=tmp_db)
    status = get_status([h], db_path=tmp_db)
    assert status[h]["state"] == "done"


def test_reopen_after_done(tmp_db):
    h = item_hash("Test", "info")
    mark_done(h, "Test", "info", db_path=tmp_db)
    assert get_status([h], db_path=tmp_db)[h]["state"] == "done"
    reopen(h, db_path=tmp_db)
    assert get_status([h], db_path=tmp_db)[h]["state"] == "open"


def test_enrich_items_adds_hash_and_state(tmp_db):
    items = [{"title": "A", "category": "urgent"}, {"title": "B", "category": "info"}]
    enriched = enrich_items_with_status(items, db_path=tmp_db)
    assert enriched[0]["state"] == "open"
    assert enriched[0]["item_hash"]
    assert len(enriched[0]["item_hash"]) == 16


def test_csrf_token_unique():
    t1 = new_token()
    t2 = new_token()
    assert t1 != t2
    assert len(t1) > 30
