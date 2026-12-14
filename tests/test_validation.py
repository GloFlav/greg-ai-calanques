"""Tests de validation outputs Claude : filter hallucinations + bounds."""

from src.ai.validation import validate_item, validate_analysis


KNOWN_SOURCES = {"wa-1", "wa-2", "pdf-3", "mail-4"}


def test_valid_item_passes():
    item = {
        "title": "Chaudiere Riviera 3 HS",
        "category": "urgent",
        "urgency_score": 85,
        "description": "Panne depuis ce matin",
        "action_needed": "Appeler Karim",
        "logement": "Riviera 3",
        "assignee": "Karim",
        "source_ids": ["wa-1", "wa-2"],
    }
    result = validate_item(item, KNOWN_SOURCES)
    assert result is not None
    assert result["title"] == "Chaudiere Riviera 3 HS"
    assert result["urgency_score"] == 85


def test_hallucinated_sources_filtered():
    item = {
        "title": "Item avec sources halluc",
        "category": "urgent",
        "urgency_score": 50,
        "description": "...",
        "source_ids": ["wa-1", "wa-FAKE-999", "img-hallucinated"],
    }
    result = validate_item(item, KNOWN_SOURCES)
    assert result is not None
    assert result["source_ids"] == ["wa-1"]


def test_item_with_no_valid_source_rejected():
    item = {
        "title": "All hallucinated",
        "category": "urgent",
        "urgency_score": 50,
        "description": "...",
        "source_ids": ["fake-1", "fake-2"],
    }
    assert validate_item(item, KNOWN_SOURCES) is None


def test_invalid_category_rejected():
    item = {
        "title": "Bad cat",
        "category": "bullshit_category",
        "urgency_score": 50,
        "source_ids": ["wa-1"],
    }
    assert validate_item(item, KNOWN_SOURCES) is None


def test_empty_title_rejected():
    item = {
        "title": "",
        "category": "urgent",
        "urgency_score": 50,
        "source_ids": ["wa-1"],
    }
    assert validate_item(item, KNOWN_SOURCES) is None


def test_urgency_score_clamped():
    item1 = {"title": "a", "category": "info", "urgency_score": 150, "source_ids": ["wa-1"]}
    assert validate_item(item1, KNOWN_SOURCES)["urgency_score"] == 100
    item2 = {"title": "b", "category": "info", "urgency_score": -5, "source_ids": ["wa-1"]}
    assert validate_item(item2, KNOWN_SOURCES)["urgency_score"] == 0


def test_urgency_score_non_int_defaults_to_zero():
    item = {"title": "t", "category": "info", "urgency_score": "oops", "source_ids": ["wa-1"]}
    assert validate_item(item, KNOWN_SOURCES)["urgency_score"] == 0


def test_long_title_truncated():
    item = {"title": "x" * 500, "category": "info", "urgency_score": 10, "source_ids": ["wa-1"]}
    assert len(validate_item(item, KNOWN_SOURCES)["title"]) == 200


def test_validate_analysis_filters_and_caps():
    analysis = {
        "briefing": "ok",
        "items": [
            {"title": "ok", "category": "urgent", "urgency_score": 80, "source_ids": ["wa-1"]},
            {"title": "", "category": "urgent", "urgency_score": 80, "source_ids": ["wa-1"]},
            {"title": "bad", "category": "nope", "urgency_score": 80, "source_ids": ["wa-1"]},
            {"title": "ok2", "category": "info", "urgency_score": 10, "source_ids": ["fake"]},
        ],
    }
    result = validate_analysis(analysis, KNOWN_SOURCES)
    assert len(result["items"]) == 1
    assert result["briefing"] == "ok"


def test_sous_taches_structurees_conservees_et_bornees():
    from src.ai.validation import validate_item
    item = {
        "title": "Volta", "category": "action_jour", "urgency_score": 60, "source_ids": ["a"],
        "steps": [{"owner": "Thomas", "action": "Appelle Volta pour confirmer le titulaire."}] * 9 + [{"owner": "x"}],
        "deadline": "15/12 00h00",
    }
    out = validate_item(item, {"a"})
    assert len(out["ai_steps"]) == 6
    assert out["ai_steps"][0] == {"owner": "Thomas", "text": "Appelle Volta pour confirmer le titulaire."}
    assert out["deadline"] == "15/12"


def test_code_d_acces_masque():
    from src.ai.validation import mask_access_codes
    assert "1907B" not in mask_access_codes("Local : changer le code 1907B diffusé dans le groupe")
    assert mask_access_codes("Devis n° 2026-1187 de 180 € HT") == "Devis n° 2026-1187 de 180 € HT"
    assert mask_access_codes("Réservation R2734 le 13/12") == "Réservation R2734 le 13/12"


def test_code_masque_apres_deux_points():
    from src.ai.validation import mask_access_codes
    out = mask_access_codes("je viens de donner le code du local à Lucas : 1907B. Pense à le changer")
    assert "1907B" not in out and "[code masqué]" in out
    assert mask_access_codes("il manque le nouveau code wifi, arrivée à 16h30") == "il manque le nouveau code wifi, arrivée à 16h30"
