"""Prevision et perspective : agrege les connecteurs MCP pour produire :
- Previsions court terme (aujourd'hui + 48h) : arrivees, departs, menages a planifier
- Perspective semaine : stats de performance (tâches closes, ouvertes, en retard)
"""

from datetime import datetime, timedelta
from .mcp_connectors import PMSConnector, WeatherConnector, CalendarConnector


def compute_forecast() -> dict:
    """Agrege les previsions court terme pour affichage dashboard."""
    pms = PMSConnector()
    weather = WeatherConnector()
    calendar = CalendarConnector()

    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")

    reservations = pms.fetch_reservations(today, (now + timedelta(days=3)).strftime("%Y-%m-%d"))
    arrivees_today = [r for r in reservations if r["arrivee"].startswith(today)]
    arrivees_tomorrow = [r for r in reservations if r["arrivee"].startswith(tomorrow)]
    departs_today = [r for r in reservations if r["depart"].startswith(today)]
    menages_a_planifier = len(departs_today)

    forecast_meteo = weather.forecast(days_ahead=3)
    events_today = [e for e in calendar.fetch_events(today, today) if e["date"].startswith(today)]

    unpaid = [r for r in reservations if not r.get("paye", True)]

    return {
        "arrivees_today": len(arrivees_today),
        "arrivees_tomorrow": len(arrivees_tomorrow),
        "departs_today": len(departs_today),
        "menages_a_planifier": menages_a_planifier,
        "events_today": len(events_today),
        "paiements_en_attente": len(unpaid),
        "meteo_today": forecast_meteo[0] if forecast_meteo else None,
        "meteo_tomorrow": forecast_meteo[1] if len(forecast_meteo) > 1 else None,
        "arrivees_today_details": [
            {"logement": r["logement"], "heure": r["arrivee"].split()[1][:5] if " " in r["arrivee"] else "",
             "client": r["client"], "paye": r.get("paye", True)}
            for r in arrivees_today
        ],
    }


def compute_perspective(items: list[dict], db_action_log: list[dict] | None = None) -> dict:
    """Calcule les stats de la semaine pour la section Perspective.

    db_action_log : optionnel, logs des 7 derniers jours pour traquer les closed/open.
    Si None, derive depuis les items courants.
    """
    total = len(items)
    by_cat = {"urgent": 0, "action_jour": 0, "suivi": 0, "info": 0}
    by_state = {"open": 0, "done": 0, "snoozed": 0}
    avg_urgency = 0

    for item in items:
        cat = item.get("category", "info")
        state = item.get("state", "open")
        by_cat[cat] = by_cat.get(cat, 0) + 1
        by_state[state] = by_state.get(state, 0) + 1
        avg_urgency += item.get("urgency_score", 0)

    avg_urgency = round(avg_urgency / total, 1) if total else 0

    top_assignees: dict[str, int] = {}
    top_logements: dict[str, int] = {}
    for item in items:
        a = (item.get("assignee") or "").strip()
        l = (item.get("logement") or "").strip()
        if a:
            top_assignees[a] = top_assignees.get(a, 0) + 1
        if l:
            top_logements[l] = top_logements.get(l, 0) + 1

    top_assignees_sorted = sorted(top_assignees.items(), key=lambda kv: -kv[1])[:3]
    top_logements_sorted = sorted(top_logements.items(), key=lambda kv: -kv[1])[:3]

    completion_rate = round(100 * by_state["done"] / total, 0) if total else 0

    time_saved_h = round(total * 0.25, 1)

    return {
        "total": total,
        "by_cat": by_cat,
        "by_state": by_state,
        "avg_urgency": avg_urgency,
        "top_assignees": top_assignees_sorted,
        "top_logements": top_logements_sorted,
        "completion_rate": completion_rate,
        "time_saved_h": time_saved_h,
    }
