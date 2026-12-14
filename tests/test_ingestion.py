"""Tests ingestion : classification des types + parse WhatsApp."""

from pathlib import Path
from src.sources.ingestion import kind_of, parse_whatsapp_chat, summarize_inventory, RawFile
from datetime import datetime


def test_kind_classification():
    assert kind_of(".mp3") == "audio"
    assert kind_of(".OGG") == "audio"
    assert kind_of(".jpg") == "image"
    assert kind_of(".JPEG") == "image"
    assert kind_of(".pdf") == "pdf"
    assert kind_of(".eml") == "email"
    assert kind_of(".csv") == "data"
    assert kind_of(".txt") == "text"
    assert kind_of(".exe") == "other"


def test_parse_whatsapp_chat(tmp_path):
    chat = tmp_path / "chat.txt"
    chat.write_text(
        "[08/12/2026, 18:23:14] Sophie: Fini le menage\n"
        "[08/12/2026, 18:45:02] Sabrina: Merci Sophie\n"
        "Ligne de continuation du message precedent\n"
        "[09/12/2026, 07:15:30] Karim: Je passe demain\n",
        encoding="utf-8",
    )
    msgs = parse_whatsapp_chat(chat)
    assert len(msgs) == 3
    assert msgs[0]["sender"] == "Sophie"
    assert "Fini" in msgs[0]["text"]
    assert "continuation" in msgs[1]["text"]
    assert msgs[2]["sender"] == "Karim"


def test_parse_whatsapp_empty_file(tmp_path):
    chat = tmp_path / "empty.txt"
    chat.write_text("", encoding="utf-8")
    assert parse_whatsapp_chat(chat) == []


def test_summarize_inventory():
    files = [
        RawFile(path=Path("a.mp3"), ext=".mp3", size_bytes=1024, kind="audio", modified_at=datetime.now()),
        RawFile(path=Path("b.jpg"), ext=".jpg", size_bytes=2048, kind="image", modified_at=None),
        RawFile(path=Path("c.jpg"), ext=".jpg", size_bytes=4096, kind="image", modified_at=None),
    ]
    summary = summarize_inventory(files)
    assert summary["total_files"] == 3
    assert summary["by_kind"]["audio"] == 1
    assert summary["by_kind"]["image"] == 2


def test_messages_en_double_dedoublonnes_et_identifiants_stables():
    from src.sources.normalization import Observation, _dedupe_messages, _stable_ids
    def obs(file, text):
        return Observation("wa-1-0", file, "whatsapp", "09/12/2026 14:06", "Sabrina Benali", None, text)
    a = _stable_ids(_dedupe_messages([obs("Karim/_chat.txt", "Karim tu as vu pour Volta ?"),
                                      obs("_chat 2.txt", "Karim tu as vu pour Volta ?"),
                                      obs("Karim/_chat.txt", "Autre message")]))
    assert len(a) == 2
    b = _stable_ids(_dedupe_messages([obs("Karim/_chat.txt", "Nouveau message arrivé avant"),
                                      obs("Karim/_chat.txt", "Karim tu as vu pour Volta ?")]))
    assert a[0].obs_id == b[1].obs_id
