"""Simulateur WhatsApp : envoie des payloads format Meta Cloud API au webhook.

Usage :
    python scripts/simulate_whatsapp.py              # envoie 10 messages realistes
    python scripts/simulate_whatsapp.py --rapid 30   # 30 messages en rapid-fire pour test charge
    python scripts/simulate_whatsapp.py --signed     # ajoute signature HMAC (si META_APP_SECRET defini)
"""

import argparse
import hashlib
import hmac
import json
import os
import random
import sys
import time
from pathlib import Path
import urllib.request

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(PROJECT_ROOT / ".env")


ENDPOINT = os.getenv("GREG_WEBHOOK_URL", "http://127.0.0.1:8765/webhook/whatsapp")
PHONE_NUMBER_ID = "123456789012345"

SCENARIO = [
    ("Sophie Menage", "33612345601", "Fini le logement Vieux Port. RAS sauf plinthe decollee au salon."),
    ("Sabrina", "33612345602", "OK merci Sophie, je mets Karim sur la plinthe demain matin."),
    ("Karim Maintenance", "33612345603", "Je passe au Vieux Port vers 9h pour la plinthe."),
    ("Client Riviera 3", "33612345604", "Bonjour, douche froide depuis ce matin, pas d'eau chaude. Vol demain 14h, besoin de solution rapide SVP."),
    ("Sabrina", "33612345602", "On arrive dans l'heure, desolee pour la gene."),
    ("Karim Maintenance", "33612345603", "Je bascule sur Riviera 3, chaudiere a verifier. Vieux Port fini."),
    ("Karim Maintenance", "33612345603", "Chaudiere Riviera 3 HS, piece commandee, livraison demain 10h. J'ai propose chauffage d'appoint en attendant."),
    ("Client Riviera 3", "33612345604", "Merci pour la rapidite, chauffage d'appoint OK."),
    ("Sophie Menage", "33612345601", "Check-out Panier 2 fait, cles deposees chez vous Sabrina."),
    ("Client Calanques 7", "33612345605", "Serrure bloquee en sortant ce matin, j'ai du laisser la porte ouverte 10 min le temps que le voisin m'aide. A regarder SVP."),
]


def build_meta_payload(sender_name: str, from_number: str, text: str, timestamp: int | None = None) -> dict:
    """Construit un payload format Meta Cloud API (webhook incoming message)."""
    if timestamp is None:
        timestamp = int(time.time())
    message_id = "wamid." + "".join(random.choices("0123456789ABCDEF", k=24))
    return {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "WHATSAPP_BUSINESS_ACCOUNT_ID",
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {
                        "display_phone_number": "33180000000",
                        "phone_number_id": PHONE_NUMBER_ID,
                    },
                    "contacts": [{
                        "profile": {"name": sender_name},
                        "wa_id": from_number,
                    }],
                    "messages": [{
                        "from": from_number,
                        "id": message_id,
                        "timestamp": str(timestamp),
                        "text": {"body": text},
                        "type": "text",
                    }],
                },
                "field": "messages",
            }],
        }],
    }


def sign_payload(raw_body: bytes) -> str | None:
    secret = os.getenv("META_APP_SECRET", "")
    if not secret:
        return None
    return "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def post_message(payload: dict, signed: bool = False) -> int:
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if signed:
        sig = sign_payload(body)
        if sig:
            headers["X-Hub-Signature-256"] = sig
    req = urllib.request.Request(ENDPOINT, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        print(f"  HTTP error : {e.code} {e.reason}")
        return e.code
    except Exception as e:
        print(f"  Erreur reseau : {e}")
        return 0


def main():
    parser = argparse.ArgumentParser(description="Simulateur WhatsApp webhook")
    parser.add_argument("--rapid", type=int, help="Envoie N messages aleatoires en rafale pour test charge")
    parser.add_argument("--signed", action="store_true", help="Ajoute signature HMAC (necessite META_APP_SECRET)")
    parser.add_argument("--delay", type=float, default=0.5, help="Delai entre messages en secondes")
    args = parser.parse_args()

    print(f"Endpoint : {ENDPOINT}")

    if args.rapid:
        print(f"Rafale de {args.rapid} messages aleatoires...")
        for i in range(args.rapid):
            sender, number, text = random.choice(SCENARIO)
            payload = build_meta_payload(sender, number, text + f" [msg {i+1}]")
            status = post_message(payload, signed=args.signed)
            print(f"  [{i+1}/{args.rapid}] {sender[:20]:>20} -> HTTP {status}")
            time.sleep(args.delay)
    else:
        print(f"Scenario realiste ({len(SCENARIO)} messages)...")
        base_ts = int(time.time()) - len(SCENARIO) * 60
        for i, (sender, number, text) in enumerate(SCENARIO):
            payload = build_meta_payload(sender, number, text, timestamp=base_ts + i * 60)
            status = post_message(payload, signed=args.signed)
            print(f"  [{i+1}/{len(SCENARIO)}] {sender[:20]:>20} -> HTTP {status} : {text[:60]}")
            time.sleep(args.delay)

    print("\nTermine. Les messages sont dans output/whatsapp_inbox.jsonl.")


if __name__ == "__main__":
    main()
