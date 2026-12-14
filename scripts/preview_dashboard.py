"""Genere un dashboard de preview avec un analysis_result mock pour voir le rendu visuel.

Usage :
    python scripts/preview_dashboard.py

Produit : output/dashboard.html pre-rempli avec des items realistes
"""

from pathlib import Path
import sys
import json
from dataclasses import asdict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.ingestion import list_files
from src.normalization import normalize_all
from src.render import render_dashboard


MOCK_ANALYSIS = {
    "briefing": (
        "Trois sujets a traiter avant 10h : chaudiere Riviera 3 en attente de piece, "
        "serrure Calanques 7 a diagnostiquer, livraison de linge decalee a 15h. "
        "Deux check-in cet apres-midi, un paiement en relance sur Calanques 7."
    ),
    "items": [
        {
            "title": "Chaudiere Riviera 3 HS - piece attendue 10h, client vol demain 14h",
            "category": "urgent",
            "urgency_score": 95,
            "description": (
                "La chaudiere du Riviera 3 est HS depuis hier matin, Karim a commande la piece "
                "livraison prevue aujourd'hui vers 10h. Chauffage d'appoint place en attendant. "
                "Le client voyage demain a 14h : la reparation doit etre terminee avant son depart."
            ),
            "action_needed": "Confirmer la livraison a 10h, prevoir Karim sur place dans la foulee, informer le client des que repare.",
            "logement": "Riviera 3",
            "assignee": "Karim Maintenance",
            "source_ids": ["wa-5-3", "wa-5-5", "wa-5-6"],
        },
        {
            "title": "Serrure bloquee Calanques 7 - client expose en sortant hier",
            "category": "urgent",
            "urgency_score": 82,
            "description": (
                "Le client de Calanques 7 a signale hier soir que la serrure a ete bloquee en sortant, "
                "il a du laisser la porte ouverte 10 minutes. Securite du logement a risque."
            ),
            "action_needed": "Karim passe aujourd'hui pour diagnostic serrure, prevoir remplacement si necessaire.",
            "logement": "Calanques 7",
            "assignee": "Karim Maintenance",
            "source_ids": ["wa-5-9", "wa-5-10"],
        },
        {
            "title": "Livraison linge decalee de 9h a 15h - 40 kits",
            "category": "action_jour",
            "urgency_score": 60,
            "description": (
                "La blanchisserie annonce une panne camionnette, la livraison des 40 kits de linge "
                "est repoussee a 15h au lieu de 9h. Risque : les check-in de 14h et 16h necessitent "
                "du linge frais."
            ),
            "action_needed": "Verifier stock de linge actuel, organiser roulement pour couvrir les check-in de l'apres-midi.",
            "logement": "",
            "assignee": "Sophie Menage",
            "source_ids": ["mail-3"],
        },
        {
            "title": "Check-in 16h Panier 2 - nouvelle reservation Durand, 1er sejour",
            "category": "action_jour",
            "urgency_score": 55,
            "description": (
                "Nouvelle reservation confirmee hier soir pour Panier 2 : arrivee 10/12 16h, "
                "client Durand, 2 personnes, 3 nuits. Premier sejour chez nous, accueil soigne recommande."
            ),
            "action_needed": "Preparer kit accueil, verifier que le logement est en ordre, envoyer SMS de bienvenue vers 15h.",
            "logement": "Panier 2",
            "assignee": "Sophie Menage",
            "source_ids": ["wa-5-11", "data-4"],
        },
        {
            "title": "Facture Proprete Mediterranee 259,20 TTC recue",
            "category": "action_jour",
            "urgency_score": 45,
            "description": (
                "Facture 2026-12-0847 de Proprete Mediterranee pour menages du 08-09/12 et "
                "intervention urgence Riviera 3. Total 259,20 TTC, echeance 09/01/2027."
            ),
            "action_needed": "Enregistrer en compta, prevoir reglement avant echeance.",
            "logement": "",
            "assignee": "",
            "source_ids": ["pdf-2"],
        },
        {
            "title": "Paiement Calanques 7 en attente - client Rossi arrive aujourd'hui 14h",
            "category": "action_jour",
            "urgency_score": 50,
            "description": (
                "Le paiement pour la reservation Calanques 7 (arrivee 10/12 14h, Rossi, 2 pers) "
                "est toujours en attente. Relance envoyee le 08/12 sans reponse."
            ),
            "action_needed": "Contacter Rossi par telephone avant 13h pour confirmer paiement, sinon suspendre check-in.",
            "logement": "Calanques 7",
            "assignee": "Sabrina",
            "source_ids": ["data-4"],
        },
        {
            "title": "Plinthe decollee salon Vieux Port - a reparer",
            "category": "suivi",
            "urgency_score": 30,
            "description": (
                "Sophie a signale hier soir que la plinthe du salon de Vieux Port est decollee. "
                "Karim a fini l'intervention en passant ce matin."
            ),
            "action_needed": "Verifier avec Karim que la reparation est faite avant le prochain check-in (10/12 16h Dupont).",
            "logement": "Vieux Port",
            "assignee": "Karim Maintenance",
            "source_ids": ["wa-5-0", "wa-5-2"],
        },
        {
            "title": "Degat visible sur photo Vieux Port - tache humide mur",
            "category": "suivi",
            "urgency_score": 40,
            "description": (
                "Photo partagee hier montrant une tache humide sur le mur du salon Vieux Port, "
                "potentielle infiltration. A faire verifier par Karim lors de son prochain passage."
            ),
            "action_needed": "Diagnostic infiltration avant la fin de semaine, verifier si plombier necessaire.",
            "logement": "Vieux Port",
            "assignee": "Karim Maintenance",
            "source_ids": ["img-1"],
        },
        {
            "title": "Panier 5 - arrivee Zhang depuis CDG vers 17h",
            "category": "info",
            "urgency_score": 25,
            "description": (
                "Client Zhang arrive aujourd'hui vers 17h, vol depuis CDG a 15h. "
                "Logement pret, cles en boite securisee."
            ),
            "action_needed": "",
            "logement": "Panier 5",
            "assignee": "",
            "source_ids": ["data-4"],
        },
        {
            "title": "Check-out Panier 2 effectue hier, cles chez Sabrina",
            "category": "info",
            "urgency_score": 15,
            "description": (
                "Sophie a confirme le check-out Panier 2 hier soir, cles deposees chez Sabrina. "
                "Logement pret pour le check-in Durand 16h aujourd'hui."
            ),
            "action_needed": "",
            "logement": "Panier 2",
            "assignee": "",
            "source_ids": ["wa-5-8"],
        },
    ],
}


def main():
    # Charger les observations existantes
    files = list_files(PROJECT_ROOT / "test_data" / "sample")
    print(f"Observations : extraction de {len(files)} fichiers...")
    observations = normalize_all(files, verbose=False)
    observations_index = {o.obs_id: asdict(o) for o in observations}
    print(f"  {len(observations)} observations indexees.")

    # Sauvegarder analysis mock pour debug
    analysis_path = PROJECT_ROOT / "output" / "analysis.json"
    analysis_path.parent.mkdir(parents=True, exist_ok=True)
    analysis_path.write_text(json.dumps(MOCK_ANALYSIS, ensure_ascii=False, indent=2), encoding="utf-8")

    # Rendu
    output_path = PROJECT_ROOT / "output" / "dashboard.html"
    render_dashboard(
        analysis_result=MOCK_ANALYSIS,
        observations_index=observations_index,
        output_path=output_path,
        template_dir=PROJECT_ROOT / "templates",
    )
    print(f"\nDashboard de preview genere : {output_path}")
    print(f"  {len(MOCK_ANALYSIS['items'])} items mock injectes.")


if __name__ == "__main__":
    main()
