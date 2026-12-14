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


# Icones SVG Lucide-style, 20x20, stroke currentColor. On les embed en inline
# dans le dashboard, pas de dependance externe, pas d'emoji.
_ICON_CHAT = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>'
_ICON_MAIL = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>'
_ICON_BUILDING = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4"/><path d="M8 6h.01"/><path d="M16 6h.01"/><path d="M12 6h.01"/><path d="M12 10h.01"/><path d="M12 14h.01"/><path d="M16 10h.01"/><path d="M16 14h.01"/><path d="M8 10h.01"/><path d="M8 14h.01"/></svg>'
_ICON_HASH = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="4" x2="20" y1="9" y2="9"/><line x1="4" x2="20" y1="15" y2="15"/><line x1="10" x2="8" y1="3" y2="21"/><line x1="16" x2="14" y1="3" y2="21"/></svg>'
_ICON_CALENDAR = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="18" x="3" y="4" rx="2" ry="2"/><line x1="16" x2="16" y1="2" y2="6"/><line x1="8" x2="8" y1="2" y2="6"/><line x1="3" x2="21" y1="10" y2="10"/></svg>'
_ICON_SUN = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></svg>'
_ICON_USERS = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>'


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
    icon = _ICON_CHAT
    status = "connected"

    def __init__(self, export_dir: Path | None = None):
        self.export_dir = export_dir

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        logger.info(f"WhatsApp MCP: fetch depuis {self.export_dir}")
        return []


class SlackConnector:
    name = "Slack"
    icon = _ICON_HASH
    status = "connected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class TeamsConnector:
    name = "Teams"
    icon = _ICON_USERS
    status = "disconnected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class GoogleChatConnector:
    name = "Google Chat"
    icon = _ICON_CHAT
    status = "disconnected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class GmailConnector:
    name = "Gmail"
    icon = _ICON_MAIL
    status = "connected"

    def fetch(self, since=None, until=None) -> list[MCPObservation]:
        return []


class PMSConnector:
    """Property Management System : reservations, arrivees, departs, menages."""
    name = "PMS (Smoobu)"
    icon = _ICON_BUILDING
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
    """Previsions meteo : impact sur les arrivees, les menages exterieurs, etc."""
    name = "Meteo Marseille"
    icon = _ICON_SUN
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
    icon = _ICON_CALENDAR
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
