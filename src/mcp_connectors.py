"""Stubs de connecteurs MCP (Model Context Protocol) pour les outils metier de Greg AI.

Interface commune : chaque connecteur expose `fetch(since_iso, until_iso)` qui retourne
des observations normalisees. Dans le vrai produit, chaque connecteur serait un serveur
MCP dedie (Anthropic standard, cf. modelcontextprotocol.io).

Ici : stubs qui lisent des fichiers locaux ou generent des donnees realistes pour demo.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol
import logging
import random


logger = logging.getLogger("greg.mcp")


@dataclass
class MCPObservation:
    source: str
    external_id: str
    timestamp: str
    sender: str
    content: str
    kind: str
    metadata: dict


class MCPConnector(Protocol):
    name: str
    icon: str
    status: str
    def fetch(self, since: str | None = None, until: str | None = None) -> list[MCPObservation]: ...


class WhatsAppConnector:
    name = "WhatsApp"
    icon = "&#128241;"
    status = "connected"

    def __init__(self, export_dir: Path | None = None):
        self.export_dir = export_dir

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        logger.info(f"WhatsApp MCP: fetch depuis {self.export_dir}")
        return []


class SlackConnector:
    name = "Slack"
    icon = "&#128172;"
    status = "connected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class TeamsConnector:
    name = "Teams"
    icon = "&#128081;"
    status = "disconnected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class GoogleChatConnector:
    name = "Google Chat"
    icon = "&#128172;"
    status = "disconnected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class GmailConnector:
    name = "Gmail"
    icon = "&#9993;"
    status = "connected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class PMSConnector:
    """Property Management System : reservations, arrivees, departs, menages."""
    name = "PMS (Smoobu)"
    icon = "&#127970;"
    status = "connected"

    def fetch_reservations(self, from_date: str, to_date: str) -> list[dict]:
        """Retourne les reservations entre deux dates (mock realistes)."""
        return [
            {"logement": "Vieux Port", "arrivee": "2026-12-11 16:00", "depart": "2026-12-14 11:00",
             "client": "Dupont", "nb": 2, "paye": True, "notes": "arrivee tardive 22h"},
            {"logement": "Panier 2", "arrivee": "2026-12-11 16:00", "depart": "2026-12-14 10:00",
             "client": "Durand", "nb": 2, "paye": True, "notes": "premier sejour"},
            {"logement": "Calanques 7", "arrivee": "2026-12-11 14:00", "depart": "2026-12-13 11:00",
             "client": "Rossi", "nb": 2, "paye": False, "notes": "relance sans reponse"},
            {"logement": "Riviera 3", "arrivee": "2026-12-12 15:00", "depart": "2026-12-15 10:00",
             "client": "Martinez", "nb": 4, "paye": True, "notes": "famille enfants"},
        ]


class WeatherConnector:
    """Previsions meteo : impact sur les arrivees, les ménages exterieurs, etc."""
    name = "Meteo Marseille"
    icon = "&#9728;"
    status = "connected"

    def forecast(self, days_ahead: int = 3) -> list[dict]:
        base = datetime.now()
        conditions = ["ensoleille", "nuageux", "pluvieux", "orageux"]
        return [
            {"date": (base + timedelta(days=i)).strftime("%Y-%m-%d"),
             "condition": conditions[i % len(conditions)],
             "temp_min": 10 + random.randint(-2, 4),
             "temp_max": 15 + random.randint(-2, 6)}
            for i in range(days_ahead)
        ]


class CalendarConnector:
    name = "Calendrier Google"
    icon = "&#128197;"
    status = "connected"

    def fetch_events(self, from_date: str, to_date: str) -> list[dict]:
        return [
            {"title": "RDV plombier Riviera 3", "date": "2026-12-11 10:00", "logement": "Riviera 3"},
            {"title": "Livraison linge blanchisserie", "date": "2026-12-11 15:00", "logement": None},
        ]


ALL_CONNECTORS: list[MCPConnector] = [
    WhatsAppConnector(),
    GmailConnector(),
    PMSConnector(),
    SlackConnector(),
    CalendarConnector(),
    WeatherConnector(),
    TeamsConnector(),
    GoogleChatConnector(),
]


def connector_summary() -> list[dict]:
    """Retourne la liste des connecteurs avec leur statut pour affichage dashboard."""
    return [
        {"name": c.name, "icon": c.icon, "status": c.status}
        for c in ALL_CONNECTORS
    ]
