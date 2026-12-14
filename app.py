"""Serveur FastAPI pour mode interactif : auth, DB, actions (done, draft mail).

Usage :
    uvicorn app:app --reload --port 8765
    # ou
    python app.py

Env :
    DASHBOARD_PASSWORD      Active l'auth si defini.
    ANTHROPIC_API_KEY       Pour generer les drafts de mail.
    GREG_INPUT_DIR          Dossier source (defaut : test_data/sample).
"""

import os
import json
import logging
from pathlib import Path
from dataclasses import asdict
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Response, Form, HTTPException, Depends, status
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

from src.logging_setup import setup_logging
from src.ingestion import list_files
from src.normalization import normalize_all
from src.render import render_dashboard
from src.db import init_db, enrich_items_with_status, mark_done, reopen, log_action, item_hash, transition
from src.mail_draft import generate_draft
from src.auth import is_auth_enabled, verify_password, create_session, verify_session
from src.rate_limit import default_limiter, write_limiter, webhook_limiter
from src.csrf import new_token as new_csrf_token, verify as verify_csrf, CSRF_COOKIE_NAME
from src.whatsapp_webhook import (
    verify_challenge, verify_signature, parse_meta_payload, persist_messages,
)


logger = setup_logging(level=os.getenv("LOG_LEVEL", "INFO"))

app = FastAPI(title="Greg AI", version="0.1.0")

from fastapi.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1024)

PROJECT_ROOT = Path(__file__).resolve().parent
INPUT_DIR = Path(os.getenv("GREG_INPUT_DIR", PROJECT_ROOT / "test_data" / "sample"))
OUTPUT_DIR = PROJECT_ROOT / "output"
STATIC_DIR = PROJECT_ROOT / "static"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR.mkdir(parents=True, exist_ok=True)

# Favicon + assets brand Greg AI
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Media manipulables : photos, vocaux, PDFs des observations. Read-only, sans traversal.
MEDIA_ROOTS = {
    "sample": PROJECT_ROOT / "test_data" / "sample",
    "vrai_export": PROJECT_ROOT / "test_data" / "vrai_export",
}


def _current_user(request: Request) -> str:
    """Nom du user connecte, fallback anonymous."""
    try:
        session = verify_session(request.cookies.get("greg_session", ""))
        return session.get("user", "Sabrina") if session else "Sabrina"
    except Exception:
        return "Sabrina"

# React Vite app (build dans web_dist/). Servi sur /app/ apres `cd web && npm run build`.
WEB_DIST = PROJECT_ROOT / "web_dist"
if WEB_DIST.exists():
    app.mount("/app", StaticFiles(directory=str(WEB_DIST), html=True), name="react_app")

init_db()


def _load_cached_analysis() -> dict:
    """Charge analysis.json s'il existe (genere par main.py), sinon mock."""
    analysis_path = OUTPUT_DIR / "analysis.json"
    if analysis_path.exists():
        try:
            return json.loads(analysis_path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.error(f"Impossible de lire analysis.json : {e}")
    return {"briefing": "Aucune analyse chargee. Lance : python main.py --input-dir <dir>", "items": []}


def _load_observations_index() -> dict[str, dict]:
    obs_path = OUTPUT_DIR / "observations.json"
    if obs_path.exists():
        try:
            data = json.loads(obs_path.read_text(encoding="utf-8"))
            return {o["obs_id"]: o for o in data}
        except Exception:
            pass
    # Fallback : re-normalise depuis INPUT_DIR
    try:
        files = list_files(INPUT_DIR)
        observations = normalize_all(files, verbose=False)
        return {o.obs_id: asdict(o) for o in observations}
    except Exception as e:
        logger.error(f"Impossible de charger les observations : {e}")
        return {}


# ============ ROUTES AUTH ============


LOGIN_PAGE = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="UTF-8"><title>Greg AI - Connexion</title>
<script src="https://cdn.tailwindcss.com"></script>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>body{font-family:'Inter',sans-serif}</style>
</head><body class="bg-slate-50 min-h-screen flex items-center justify-center">
<div class="bg-white rounded-xl shadow-lg p-8 w-full max-w-md border border-slate-200">
  <div class="flex items-center gap-3 mb-6">
    <svg width="40" height="44" viewBox="0 0 48 52"><polygon points="24,2 44,13 44,37 24,48 4,37 4,13" fill="none" stroke="#4d4084" stroke-width="1.5"/><polygon points="24,2 44,13 24,25" fill="#ff5100"/><polygon points="44,13 44,37 24,25" fill="#f44c7f"/><polygon points="44,37 24,48 24,25" fill="#4d4084"/><polygon points="24,48 4,37 24,25" fill="#10cfc9"/><polygon points="4,37 4,13 24,25" fill="#93d500"/><polygon points="4,13 24,2 24,25" fill="#4d4084" fill-opacity="0.7"/></svg>
    <div><h1 class="text-xl font-bold text-[#4d4084]">Greg AI</h1><p class="text-xs text-slate-500">Dashboard conciergerie</p></div>
  </div>
  {error}
  <form method="POST" action="/login" class="space-y-4">
    <div>
      <label class="block text-sm font-medium text-slate-700 mb-1">Mot de passe</label>
      <input type="password" name="password" required autofocus class="w-full px-3 py-2 border border-slate-300 rounded-lg focus:outline-none focus:border-[#4d4084] focus:ring-1 focus:ring-[#4d4084]">
    </div>
    <button type="submit" class="w-full bg-[#4d4084] text-white font-semibold py-2.5 rounded-lg hover:bg-[#3d335f] transition-colors">Se connecter</button>
  </form>
</div></body></html>"""


@app.get("/login", response_class=HTMLResponse)
async def login_page(error: str = ""):
    error_html = f'<div class="bg-red-50 border border-red-200 text-red-700 text-sm px-3 py-2 rounded-md mb-4">{error}</div>' if error else ""
    return HTMLResponse(LOGIN_PAGE.format(error=error_html))


@app.post("/login")
async def login_submit(request: Request, password: str = Form(...)):
    default_limiter.check(request)
    if not is_auth_enabled():
        return RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_password(password):
        log_action("login_failed", None, {"ip": "n/a"}, actor="anonymous")
        return RedirectResponse("/login?error=Mot+de+passe+incorrect", status_code=status.HTTP_303_SEE_OTHER)
    token = create_session()
    csrf = new_csrf_token()
    log_action("login_ok", None, None, actor="sabrina")
    resp = RedirectResponse("/", status_code=status.HTTP_303_SEE_OTHER)
    resp.set_cookie("greg_session", token, httponly=True, samesite="lax", max_age=8 * 3600)
    resp.set_cookie(CSRF_COOKIE_NAME, csrf, httponly=False, samesite="lax", max_age=8 * 3600)
    return resp


@app.post("/logout")
async def logout():
    resp = RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)
    resp.delete_cookie("greg_session")
    return resp


def _require_session(request: Request):
    if not is_auth_enabled():
        return True
    token = request.cookies.get("greg_session")
    if not verify_session(token):
        raise HTTPException(status_code=401, detail="unauthorized")
    return True


# ============ DASHBOARD ============


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    if is_auth_enabled():
        token = request.cookies.get("greg_session")
        if not verify_session(token):
            return RedirectResponse("/login")

    return HTMLResponse(_page_html())


_PAGE_CACHE: dict = {"key": None, "html": ""}


def _state_key() -> tuple:
    """Tout ce dont depend la page : analyse, base, gabarits, styles, script."""
    paths = [OUTPUT_DIR / "analysis.json", OUTPUT_DIR / "greg.db", OUTPUT_DIR / "greg.db-wal",
             PROJECT_ROOT / "templates" / "dashboard.html", PROJECT_ROOT / "templates" / "_sources.html",
             STATIC_DIR / "app.css", STATIC_DIR / "app.js"]
    return tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in paths)


def _view(return_context: bool = False):
    analysis = _load_cached_analysis()
    obs_index = _load_observations_index()
    items = enrich_items_with_status(analysis.get("items", []))
    return render_dashboard(
        analysis_result={**analysis, "items": items},
        observations_index=obs_index,
        output_path=OUTPUT_DIR / "_served.html",
        template_dir=PROJECT_ROOT / "templates",
        embed_sources=False,
        return_context=return_context,
    )


def _page_html() -> str:
    """Page mise en cache tant que ni l'analyse ni la base n'ont change."""
    key = _state_key()
    if _PAGE_CACHE["key"] != key:
        _PAGE_CACHE["html"] = Path(_view()).read_text(encoding="utf-8")
        _PAGE_CACHE["key"] = _state_key()
    return _PAGE_CACHE["html"]


@app.get("/api/dashboard", tags=["Dashboard"])
async def api_dashboard(request: Request, _=Depends(_require_session)):
    """Toutes les donnees de la page en JSON : c'est le contrat entre le back et un front separe."""
    default_limiter.check(request)
    ctx = _view(return_context=True)
    for heavy in ("app_css", "app_js", "favicon_ico", "favicon_32", "apple_icon", "forecast", "perspective", "connectors"):
        ctx.pop(heavy, None)
    for section in ctx.get("sections", []):
        for item in section["rows"]:
            item.pop("client", None)
    return JSONResponse(json.loads(json.dumps(ctx, default=str)))


@app.get("/api/items/{item_hash_val}/sources", response_class=HTMLResponse, tags=["Dashboard"])
async def api_item_sources(item_hash_val: str, request: Request, _=Depends(_require_session)):
    """Sources d'une tache, chargees a l'ouverture du panneau (photos, mails, PDF, vocaux)."""
    default_limiter.check(request)
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    analysis = _load_cached_analysis()
    obs_index = _load_observations_index()
    item = next((i for i in enrich_items_with_status(analysis.get("items", [])) if i["item_hash"] == item_hash_val), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Tache inconnue")
    item["source_details"] = [
        obs_index.get(sid, {"source_file": sid, "source_type": "inconnu", "text": ""}) for sid in item.get("source_ids", [])
    ]
    from src.render import source_view
    item["sources_view"] = [source_view(o, item) for o in item["source_details"]]
    env = Environment(loader=FileSystemLoader(str(PROJECT_ROOT / "templates")), autoescape=select_autoescape(["html"]))
    return HTMLResponse(env.get_template("_sources.html").render(item=item))


# ============ ACTIONS ============


@app.post("/api/items/{item_hash_val}/done")
async def api_mark_done(item_hash_val: str, request: Request, _=Depends(_require_session)):
    try:
        body = await request.json()
    except Exception:
        body = {}
    title = str(body.get("title", "")).strip()[:200]
    category = str(body.get("category", "")).strip().lower()
    note = body.get("note")
    if not title or not category:
        raise HTTPException(status_code=400, detail="title et category requis")
    expected_hash = item_hash(title, category)
    if expected_hash != item_hash_val:
        raise HTTPException(status_code=400, detail="hash ne matche pas (anti-tampering)")
    mark_done(item_hash_val, title, category, note=note)
    return {"ok": True, "state": "done"}


@app.post("/api/items/{item_hash_val}/reopen")
async def api_reopen(item_hash_val: str, _=Depends(_require_session)):
    reopen(item_hash_val)
    return {"ok": True, "state": "open"}


@app.post("/api/items/{item_hash_val}/draft-mail")
async def api_draft_mail(item_hash_val: str, request: Request, _=Depends(_require_session)):
    try:
        body = await request.json()
    except Exception:
        body = {}
    item = body.get("item") or {}
    if (item.get("item_hash") or item.get("task_id")) != item_hash_val:
        raise HTTPException(status_code=400, detail="La tache ne correspond pas a l'identifiant")

    obs_index = _load_observations_index()
    sources = [obs_index[sid] for sid in item.get("source_ids", []) if sid in obs_index]

    try:
        draft = generate_draft(item, context_sources=sources)
    except Exception as e:
        logger.error(f"Erreur draft mail : {e}")
        raise HTTPException(status_code=500, detail=f"Erreur generation : {e}")

    from src.db import add_relance
    relance_id = add_relance(
        item_hash_val, draft.get("to", "") or body.get("to", ""), draft.get("subject", ""),
        draft.get("body", ""), actor=_current_user(request),
    )
    log_action("relance_preparee", item_hash_val, {"relance_id": relance_id, "subject": draft.get("subject", "")[:100]},
               actor=_current_user(request))
    return {**draft, "relance_id": relance_id}


@app.post("/api/relances", tags=["Dashboard"])
async def api_relance(request: Request, _=Depends(_require_session)):
    """Enregistre une relance composee par regle (demande restee sans reponse). Rien n'est envoye."""
    default_limiter.check(request)
    body = await request.json()
    to, text = str(body.get("to", "")).strip()[:120], str(body.get("body", "")).strip()[:2000]
    if not to or not text:
        raise HTTPException(status_code=400, detail="Destinataire et message requis")
    from src.db import add_relance
    item_hash_val = str(body.get("item_hash", ""))[:64]
    relance_id = add_relance(item_hash_val, to, str(body.get("subject", ""))[:200], text, actor=_current_user(request))
    log_action("relance_preparee", item_hash_val, {"relance_id": relance_id, "to": to}, actor=_current_user(request))
    return {"relance_id": relance_id}


@app.post("/api/items/{item_hash_val}/confirm-send")
async def api_confirm_send(item_hash_val: str, request: Request, _=Depends(_require_session)):
    """Route placeholder : loggue l'intention, NE PAS envoyer reellement.

    Dans une vraie integration, Sabrina confirme ici et le mail part via son
    client mail avec un lien mailto: ou via une integration serveur SMTP."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    payload = {
        "subject": body.get("subject", "")[:200],
        "body_preview": body.get("body", "")[:500],
        "recipient": body.get("recipient", ""),
    }
    log_action("send_confirmed_simulated", item_hash_val, payload)
    return {"ok": True, "status": "logged", "note": "Envoi simule. Integration SMTP a brancher."}


# ============ API DEBUG / HEALTH ============


@app.get("/health", tags=["Ops"])
async def health():
    """Verification de sante de l'application et de ses dependances."""
    return {"ok": True, "auth_enabled": is_auth_enabled(), "input_dir": str(INPUT_DIR)}


@app.get("/media/{filename:path}", tags=["Dashboard"])
async def serve_media(filename: str, request: Request, _=Depends(_require_session)):
    """Sert les fichiers sources (photos, vocaux, PDF) depuis test_data/.
    Securite : pas de path traversal, matching exact sur le nom de fichier."""
    default_limiter.check(request)
    # Cherche le fichier dans tous les roots media
    for root in MEDIA_ROOTS.values():
        if not root.exists():
            continue
        # Match par basename (filename dans l'URL peut contenir des sous-chemins apres #)
        name = Path(filename).name  # protege contre ../../
        for candidate in root.rglob(name):
            if candidate.is_file():
                from fastapi.responses import FileResponse
                return FileResponse(
                    path=str(candidate),
                    headers={"Cache-Control": "max-age=3600"},
                )
    raise HTTPException(status_code=404, detail=f"Fichier non trouve : {filename}")


@app.get("/api/history", tags=["Dashboard"])
async def api_history(request: Request, limit: int = 50, _=Depends(_require_session)):
    """Journal d'audit : qui a fait quoi, quand (depuis action_log)."""
    default_limiter.check(request)
    from src.db import get_action_log
    try:
        rows = get_action_log(limit=limit)
    except Exception:
        rows = []
    return {"actions": rows}


@app.get("/api/analysis", tags=["Dashboard"])
async def api_analysis(request: Request, _=Depends(_require_session)):
    """Retourne la derniere analyse IA mise en cache."""
    default_limiter.check(request)
    return JSONResponse(_load_cached_analysis())


@app.get("/analysis.json", tags=["Dashboard"])
async def analysis_json(request: Request, _=Depends(_require_session)):
    """Alias public pour acceder au JSON brut depuis le dashboard."""
    return JSONResponse(_load_cached_analysis())


@app.get("/observations.json", tags=["Dashboard"])
async def observations_json(request: Request, _=Depends(_require_session)):
    """Observations brutes (sanitisees) utilisees pour l'analyse."""
    obs_path = OUTPUT_DIR / "observations.json"
    if not obs_path.exists():
        return JSONResponse({"detail": "Aucune analyse. Lance : python main.py --input-dir <dir>"}, status_code=404)
    return JSONResponse(json.loads(obs_path.read_text(encoding="utf-8")))


@app.post("/api/items/{item_hash_val}/transition", tags=["Dashboard"])
async def api_item_transition(
    item_hash_val: str,
    payload: dict,
    request: Request,
    _=Depends(_require_session),
):
    """Transition d'etat : open -> doing -> pending_validation -> done, ou retour."""
    write_limiter.check(request)
    new_state = (payload.get("state") or "").strip()
    try:
        transition(
            item_hash_val=item_hash_val,
            title=payload.get("title", ""),
            category=payload.get("category", "info"),
            new_state=new_state,
            actor=_current_user(request),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "state": new_state}


@app.post("/api/items/{item_hash_val}/steps/{step_index}", tags=["Dashboard"])
async def api_item_step(
    item_hash_val: str,
    step_index: int,
    payload: dict,
    request: Request,
    _=Depends(_require_session),
):
    """Coche ou decoche une sous-tache."""
    write_limiter.check(request)
    if step_index < 0 or step_index > 50:
        raise HTTPException(status_code=400, detail="Index invalide")
    from src.db import set_step
    set_step(item_hash_val, step_index, bool(payload.get("done")), actor=_current_user(request))
    return {"ok": True, "step": step_index, "done": bool(payload.get("done"))}


@app.post("/api/items/{item_hash_val}/recategorize", tags=["Dashboard"])
async def api_item_recategorize(
    item_hash_val: str,
    payload: dict,
    request: Request,
    _=Depends(_require_session),
):
    """Reclasse un item dans une nouvelle categorie (humain corrige l'IA)."""
    write_limiter.check(request)
    old = (payload.get("from") or "").strip()
    new = (payload.get("to") or "").strip()
    if new not in {"urgent", "action_jour", "suivi", "info"}:
        raise HTTPException(status_code=400, detail="Categorie invalide")
    from src.db import set_category_override
    set_category_override(item_hash_val, new, actor=_current_user(request))
    log_action(
        action="recategorize",
        item_hash_val=item_hash_val,
        payload={"title": payload.get("title", ""), "from": old, "to": new},
        actor=_current_user(request),
    )
    return {"ok": True, "from": old, "to": new}


@app.post("/api/items/{item_hash_val}/flag-ai", tags=["Dashboard"])
async def api_item_flag_ai(
    item_hash_val: str,
    payload: dict,
    request: Request,
    _=Depends(_require_session),
):
    """Flag humain : l'item est une hallucination ou mauvaise interpretation IA.
    Sert d'eval set pour ameliorer le prompt plus tard."""
    write_limiter.check(request)
    log_action(
        action="flag_ai",
        item_hash_val=item_hash_val,
        payload={
            "title": payload.get("title", ""),
            "category": payload.get("category", ""),
            "feedback_type": payload.get("feedback_type", "hallucination"),
            "note": payload.get("note", ""),
        },
        actor=_current_user(request),
    )
    return {"ok": True, "logged": True}


# ============ WEBHOOK WHATSAPP (format Meta Cloud API) ============


@app.get("/webhook/whatsapp", tags=["WhatsApp"])
async def whatsapp_verify(request: Request):
    """Verification initiale GET que Meta envoie pour valider l'endpoint."""
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")
    result = verify_challenge(mode, token, challenge)
    if result is None:
        raise HTTPException(status_code=403, detail="Verification refusee")
    return int(result) if result.isdigit() else result


@app.post("/webhook/whatsapp", tags=["WhatsApp"])
async def whatsapp_incoming(request: Request):
    """Recoit les messages entrants au format Meta Cloud API.

    Verifie la signature HMAC X-Hub-Signature-256 si META_APP_SECRET est defini.
    Rate limite a 120 req/min par IP (Meta a des rafales).
    """
    webhook_limiter.check(request)
    raw = await request.body()
    signature = request.headers.get("x-hub-signature-256")
    if not verify_signature(raw, signature):
        logger.warning(f"Signature webhook WhatsApp invalide depuis {request.client.host if request.client else '?'}")
        raise HTTPException(status_code=401, detail="Signature invalide")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="JSON invalide")
    messages = parse_meta_payload(payload)
    if messages:
        persist_messages(messages)
    return {"received": len(messages)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8765, reload=False)
