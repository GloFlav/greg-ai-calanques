"""Tests webhook WhatsApp (signature, parse Meta) + forecast + perspective."""

import hmac
import hashlib
import os
import pytest

from src.whatsapp_webhook import verify_signature, verify_challenge, parse_meta_payload
from src.forecast import compute_forecast, compute_perspective
from src.mcp_connectors import connector_summary, ALL_CONNECTORS


def test_webhook_challenge_valid(monkeypatch):
    monkeypatch.setattr("src.whatsapp_webhook.META_VERIFY_TOKEN", "my-token")
    result = verify_challenge("subscribe", "my-token", "123abc")
    assert result == "123abc"


def test_webhook_challenge_wrong_token(monkeypatch):
    monkeypatch.setattr("src.whatsapp_webhook.META_VERIFY_TOKEN", "my-token")
    assert verify_challenge("subscribe", "wrong-token", "123") is None


def test_webhook_signature_valid(monkeypatch):
    monkeypatch.setattr("src.whatsapp_webhook.META_APP_SECRET", "secret123")
    body = b'{"test": "data"}'
    sig = "sha256=" + hmac.new(b"secret123", body, hashlib.sha256).hexdigest()
    assert verify_signature(body, sig) is True


def test_webhook_signature_invalid(monkeypatch):
    monkeypatch.setattr("src.whatsapp_webhook.META_APP_SECRET", "secret123")
    assert verify_signature(b"body", "sha256=invalid") is False


def test_webhook_signature_skipped_when_no_secret(monkeypatch):
    monkeypatch.setattr("src.whatsapp_webhook.META_APP_SECRET", "")
    assert verify_signature(b"anything", None) is True


def test_parse_meta_payload_text_message():
    payload = {
        "entry": [{
            "changes": [{
                "value": {
                    "contacts": [{"wa_id": "33612345678", "profile": {"name": "Sabrina"}}],
                    "messages": [{
                        "from": "33612345678",
                        "id": "wamid.ABC",
                        "timestamp": "1700000000",
                        "text": {"body": "Bonjour Karim"},
                        "type": "text",
                    }],
                },
            }],
        }],
    }
    messages = parse_meta_payload(payload)
    assert len(messages) == 1
    assert messages[0].sender_name == "Sabrina"
    assert messages[0].text == "Bonjour Karim"
    assert messages[0].message_type == "text"


def test_parse_meta_payload_audio_message():
    payload = {
        "entry": [{
            "changes": [{
                "value": {
                    "contacts": [{"wa_id": "33612345679", "profile": {"name": "Sophie"}}],
                    "messages": [{
                        "from": "33612345679",
                        "id": "wamid.XYZ",
                        "timestamp": "1700000001",
                        "audio": {"id": "media-id-123", "mime_type": "audio/ogg"},
                        "type": "audio",
                    }],
                },
            }],
        }],
    }
    messages = parse_meta_payload(payload)
    assert messages[0].message_type == "audio"
    assert messages[0].media_url == "media-id-123"


def test_compute_forecast_returns_expected_shape():
    f = compute_forecast()
    assert "arrivees_today" in f
    assert "menages_a_planifier" in f
    assert "paiements_en_attente" in f
    assert "meteo_today" in f


def test_compute_perspective_empty():
    p = compute_perspective([])
    assert p["total"] == 0
    assert p["completion_rate"] == 0


def test_compute_perspective_with_items():
    items = [
        {"title": "A", "category": "urgent", "urgency_score": 90, "state": "done", "assignee": "Karim", "logement": "R3"},
        {"title": "B", "category": "info", "urgency_score": 20, "state": "open", "assignee": "Sophie", "logement": "VP"},
        {"title": "C", "category": "urgent", "urgency_score": 80, "state": "open", "assignee": "Karim", "logement": "R3"},
    ]
    p = compute_perspective(items)
    assert p["total"] == 3
    assert p["by_state"]["done"] == 1
    assert p["by_state"]["open"] == 2
    assert p["completion_rate"] == 33
    assert ("Karim", 2) in p["top_assignees"]
    assert ("R3", 2) in p["top_logements"]


def test_all_connectors_have_name_and_status():
    for c in ALL_CONNECTORS:
        assert c.name
        assert c.status in ("connected", "disconnected")


def test_connector_summary_matches_all():
    s = connector_summary()
    assert len(s) == len(ALL_CONNECTORS)


def test_echeances_triees_par_date():
    from src.render import _deadline_key
    d = ["12/12 16h00", "10/12", "10/12 12h00", "15/12", "10/12 14h00"]
    assert sorted(d, key=_deadline_key) == ["10/12 12h00", "10/12 14h00", "10/12", "12/12 16h00", "15/12"]


def test_double_reservation_fusionnee_avec_la_tache_ia():
    from src.cross_check import BookingConflict, merge_booking_conflicts
    c = BookingConflict("Studio Joliette", "R2735", "R2734", "Amélie Roux", "Sven Larsen",
                        "13/12/2026 14:00", "16/12/2026 11:00", "13/12/2026 18:00", "15/12/2026 11:00",
                        "2026-12-13T18:00:00", "2026-12-15T11:00:00")
    ia = {"title": "Studio Joliette : conflit 13/12, deux réservations", "logement": "Studio Joliette",
          "category": "action_jour", "urgency_score": 70, "source_ids": ["data-3"]}
    out = merge_booking_conflicts([ia], [c])
    assert len(out) == 1 and out[0]["category"] == "urgent" and out[0]["urgency_score"] >= 90
    assert len(merge_booking_conflicts([{"title": "Autre", "logement": "T3 Prado"}], [c])) == 2


def test_reponses_courtes_classees_sans_ia():
    from src.queries import classify_reply
    attendu = {
        "dacodac": "bien_recu", "done": "fait", "fait": "fait", "j'ai fini": "fait",
        "en cours": "en_cours", "je m'en occupe": "en_cours",
        "je peux pas le faire, je suis encore occupé": "indisponible",
        "fais voir": "bien_recu", "donne": "bien_recu", "serviettes récupérées 👍": "fait",
        "Qui peut passer à la blanchisserie ?": None,
    }
    for texte, label in attendu.items():
        assert classify_reply(texte) == label, texte


def test_salutations_ecartees_mais_pas_les_validations():
    from src.queries import is_small_talk
    assert is_small_talk("Bonjour à tous ☀️") and is_small_talk("Merci à tous pour aujourd'hui 💪")
    assert not is_small_talk("Ok pas de souci") and not is_small_talk("👍")


def test_expression_apprise_reutilisee_sans_ia(tmp_path, monkeypatch):
    import src.queries as q
    db = tmp_path / "t.db"
    monkeypatch.setattr(q, "DEFAULT_DB_PATH", db)
    monkeypatch.setattr(q, "learned_expressions", lambda db_path=db: [(e["kind"], e["value"]) for e in q.lexicon(db) if e["kind"].startswith("expression_")])
    assert q.classify_reply("Goudes 12 plié") is None
    assert q.learn([{"kind": "expression_fait", "value": "Plié"}, {"kind": "inconnu", "value": "x"}], 1, db) == 1
    assert q.classify_reply("Goudes 12 plié") == "fait"
    assert q.learn([{"kind": "expression_fait", "value": "plié"}], 2, db) == 0


def test_declarations_de_fin_reconnues():
    from src.queries import classify_reply
    for texte in ["Castellane : clés récupérées, ils sont installés", "Endoume : voyageurs arrivés, tout ok",
                  "Prado terminé", "Vieux-Port ok", "T3 Paradis c'est bon ✅"]:
        assert classify_reply(texte) == "fait", texte
    assert classify_reply("ok") == "bien_recu"
    assert classify_reply("ok pour 12h si pas d'arrivée le jour même") != "fait"


def test_negations_et_questions_ne_sont_jamais_classees_fait(tmp_path):
    import src.queries as q
    for texte in ["pas encore fait", "c'est pas fini", "pas reçu les serviettes", "not done yet", "c'est fait ?"]:
        assert q.classify_reply(texte) is None, texte
    db = tmp_path / "t.db"
    refuses = [{"kind": "expression_fait", "value": "c'est fait ?"}, {"kind": "expression_fait", "value": "pas fait"},
               {"kind": "expression_fait", "value": "ok"}, {"kind": "expression_fait", "value": "x" * 40},
               {"kind": "expression_fait", "value": "juliet is done"}, {"kind": "expression_fait", "value": "chambre 12"}]
    assert q.learn(refuses, 1, db) == 0
    assert q.learn([{"kind": "expression_fait", "value": "plié"}], 1, db) == 1
    assert q.learn([{"kind": "expression_en_cours", "value": "plié"}], 1, db) == 0
