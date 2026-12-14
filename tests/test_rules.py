"""Tests des regles et requetes sans IA (echeances, doubles reservations, reponses courtes, lexique)."""




def test_echeances_triees_par_date():
    from src.web.render import _deadline_key
    d = ["12/12 16h00", "10/12", "10/12 12h00", "15/12", "10/12 14h00"]
    assert sorted(d, key=_deadline_key) == ["10/12 12h00", "10/12 14h00", "10/12", "12/12 16h00", "15/12"]


def test_double_reservation_fusionnee_avec_la_tache_ia():
    from src.rules.cross_check import BookingConflict, merge_booking_conflicts
    c = BookingConflict("Studio Joliette", "R2735", "R2734", "Amélie Roux", "Sven Larsen",
                        "13/12/2026 14:00", "16/12/2026 11:00", "13/12/2026 18:00", "15/12/2026 11:00",
                        "2026-12-13T18:00:00", "2026-12-15T11:00:00")
    ia = {"title": "Studio Joliette : conflit 13/12, deux réservations", "logement": "Studio Joliette",
          "category": "action_jour", "urgency_score": 70, "source_ids": ["data-3"]}
    out = merge_booking_conflicts([ia], [c])
    assert len(out) == 1 and out[0]["category"] == "urgent" and out[0]["urgency_score"] >= 90
    assert len(merge_booking_conflicts([{"title": "Autre", "logement": "T3 Prado"}], [c])) == 2


def test_reponses_courtes_classees_sans_ia():
    from src.rules.queries import classify_reply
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
    from src.rules.queries import is_small_talk
    assert is_small_talk("Bonjour à tous ☀️") and is_small_talk("Merci à tous pour aujourd'hui 💪")
    assert not is_small_talk("Ok pas de souci") and not is_small_talk("👍")


def test_expression_apprise_reutilisee_sans_ia(tmp_path, monkeypatch):
    import src.rules.queries as q
    db = tmp_path / "t.db"
    monkeypatch.setattr(q, "DEFAULT_DB_PATH", db)
    monkeypatch.setattr(q, "learned_expressions", lambda db_path=db: [(e["kind"], e["value"]) for e in q.lexicon(db) if e["kind"].startswith("expression_")])
    assert q.classify_reply("Goudes 12 plié") is None
    assert q.learn([{"kind": "expression_fait", "value": "Plié"}, {"kind": "inconnu", "value": "x"}], 1, db) == 1
    assert q.classify_reply("Goudes 12 plié") == "fait"
    assert q.learn([{"kind": "expression_fait", "value": "plié"}], 2, db) == 0


def test_declarations_de_fin_reconnues():
    from src.rules.queries import classify_reply
    for texte in ["Castellane : clés récupérées, ils sont installés", "Endoume : voyageurs arrivés, tout ok",
                  "Prado terminé", "Vieux-Port ok", "T3 Paradis c'est bon ✅"]:
        assert classify_reply(texte) == "fait", texte
    assert classify_reply("ok") == "bien_recu"
    assert classify_reply("ok pour 12h si pas d'arrivée le jour même") != "fait"


def test_negations_et_questions_ne_sont_jamais_classees_fait(tmp_path):
    import src.rules.queries as q
    for texte in ["pas encore fait", "c'est pas fini", "pas reçu les serviettes", "not done yet", "c'est fait ?"]:
        assert q.classify_reply(texte) is None, texte
    db = tmp_path / "t.db"
    refuses = [{"kind": "expression_fait", "value": "c'est fait ?"}, {"kind": "expression_fait", "value": "pas fait"},
               {"kind": "expression_fait", "value": "ok"}, {"kind": "expression_fait", "value": "x" * 40},
               {"kind": "expression_fait", "value": "juliet is done"}, {"kind": "expression_fait", "value": "chambre 12"}]
    assert q.learn(refuses, 1, db) == 0
    assert q.learn([{"kind": "expression_fait", "value": "plié"}], 1, db) == 1
    assert q.learn([{"kind": "expression_en_cours", "value": "plié"}], 1, db) == 0


def test_etat_de_la_tache_suit_les_sous_taches():
    from src.rules.queries import state_from_steps
    assert state_from_steps("open", 1, 3) == "doing"
    assert state_from_steps("doing", 3, 3) == "pending_validation"
    assert state_from_steps("doing", 0, 3) == "open"
    assert state_from_steps("doing", 2, 3) is None
    assert state_from_steps("done", 0, 3) is None
    assert state_from_steps("open", 0, 0) is None
