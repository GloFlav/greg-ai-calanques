"""Tests de validation outputs Claude : filter hallucinations + bounds."""

from src.validation import validate_item, validate_analysis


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
