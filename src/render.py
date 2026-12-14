"""Rendu HTML du dashboard via Jinja2."""

import base64
from pathlib import Path
from datetime import datetime
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .forecast import compute_forecast, compute_perspective
from .mcp_connectors import connector_summary


_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_FAVICON_CACHE: dict[str, str] = {}


def _data_uri(filename: str, mime: str) -> str:
    """Encode un fichier static en data URI. Resultat cache en memoire."""
    if filename in _FAVICON_CACHE:
        return _FAVICON_CACHE[filename]
    path = _STATIC_DIR / filename
    if not path.exists():
        _FAVICON_CACHE[filename] = ""
        return ""
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    uri = f"data:{mime};base64,{data}"
    _FAVICON_CACHE[filename] = uri
    return uri


CATEGORY_META = {
    "urgent": {"label": "A traiter maintenant", "color": "urgent", "order": 0},
    "action_jour": {"label": "Actions du jour", "color": "action", "order": 1},
    "suivi": {"label": "A suivre", "color": "suivi", "order": 2},
    "info": {"label": "Infos", "color": "info", "order": 3},
}


def group_items(items: list[dict]) -> list[dict]:
    buckets: dict[str, list[dict]] = {k: [] for k in CATEGORY_META.keys()}
    for item in items:
        cat = item.get("category", "info")
        buckets.setdefault(cat, []).append(item)
    for cat in buckets:
        buckets[cat].sort(key=lambda x: x.get("urgency_score", 0), reverse=True)
    sections = []
    for cat, meta in sorted(CATEGORY_META.items(), key=lambda kv: kv[1]["order"]):
        if not buckets.get(cat):
            continue
        sections.append({
            "key": cat,
            "label": meta["label"],
            "color": meta["color"],
            "rows": buckets[cat],
        })
    return sections


def render_dashboard(
    analysis_result: dict,
    observations_index: dict,
    output_path: str | Path,
    template_dir: str | Path = "templates",
) -> Path:
    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("dashboard.html")

    items = analysis_result.get("items", [])
    sections = group_items(items)

    for section in sections:
        for item in section["rows"]:
            item["source_details"] = [
                observations_index.get(sid, {"source_file": sid, "source_type": "unknown", "text": ""})
                for sid in item.get("source_ids", [])
            ]

    forecast = compute_forecast()
    perspective = compute_perspective(items)
    connectors = connector_summary()

    security_report = analysis_result.get("security_report") or {}
    cross_check = analysis_result.get("cross_check_report") or {}
    html = template.render(
        briefing=analysis_result.get("briefing", ""),
        sections=sections,
        total_items=len(items),
        generated_at=datetime.now().strftime("%d/%m/%Y à %Hh%M"),
        forecast=forecast,
        perspective=perspective,
        connectors=connectors,
        security_report=security_report,
        cross_check=cross_check,
        favicon_ico=_data_uri("favicon.ico", "image/x-icon"),
        favicon_32=_data_uri("favicon-32x32.png", "image/png"),
        apple_icon=_data_uri("greg-icon.png", "image/png"),
    )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path
