"""Pipeline CLI complet : zip -> observations -> analyse IA -> dashboard HTML.

Usage :
    python main.py <chemin/export.zip> [--output output/dashboard.html]
    python main.py --input-dir chemin/deja/dezippe

Fallback automatique : si ANTHROPIC_API_KEY absente, bascule vers mode mock
(preview_dashboard.py) au lieu de crasher.

Variables d'environnement (chargees depuis .env si present) :
    ANTHROPIC_API_KEY   (requise pour analyse IA, sinon mode mock)
    GROQ_API_KEY        (requise pour transcription audio, sinon audio skippes)
"""

from pathlib import Path
from datetime import datetime, timedelta
import argparse
import json
import os
import sys
import logging
from dataclasses import asdict

from dotenv import load_dotenv

from src.ingestion import (
    extract_zip,
    extract_nested_zips,
    list_files,
    summarize_inventory,
    filter_files_by_filename_date,
)
from src.normalization import normalize_all, save_observations_json, filter_recent
from src.render import render_dashboard
from src.db import init_db, enrich_items_with_status
from src.logging_setup import setup_logging
from src.cost import CostTracker


def main():
    load_dotenv()
    logger = setup_logging(level=os.getenv("LOG_LEVEL", "INFO"))

    parser = argparse.ArgumentParser(description="Greg AI - Dashboard matinal conciergerie")
    parser.add_argument("zip_path", nargs="?", help="Chemin vers le zip Calanques & Co")
    parser.add_argument("--input-dir", help="Dossier deja dezippe (saute l'extraction)")
    parser.add_argument("--output", default="output/dashboard.html", help="Chemin HTML de sortie")
    parser.add_argument("--observations-out", default="output/observations.json")
    parser.add_argument("--analysis-out", default="output/analysis.json")
    parser.add_argument("--extract-to", default="test_data/extracted")
    parser.add_argument("--skip-ai", action="store_true", help="Saute l'appel IA (debug ingestion)")
    parser.add_argument("--force-mock", action="store_true", help="Force le mode mock meme avec cle API")
    parser.add_argument(
        "--since",
        default=None,
        help="Date ISO (YYYY-MM-DD ou YYYY-MM-DDTHH:MM) : garde les observations >= cette date. "
             "Si absent, aucun filtre. Les CSV et PDF de reference sont toujours conserves.",
    )
    parser.add_argument("--full", action="store_true", help="Force une analyse complete (l'IA relit tout le contexte).")
    parser.add_argument(
        "--context-days",
        type=int,
        default=30,
        help="Jours de contexte anterieur (messages et mails) gardes en plus de la fenetre prioritaire.",
    )
    parser.add_argument(
        "--as-of",
        default=None,
        help="Moment ou Sabrina lit la page, ISO (ex: 2026-12-10T08:00). Defaut : maintenant.",
    )
    parser.add_argument(
        "--window-hours",
        type=int,
        default=None,
        help="Fenetre glissante en heures, calculee a partir de now(). Prime sur --since.",
    )
    args = parser.parse_args()

    if not args.zip_path and not args.input_dir:
        parser.error("Fournir un zip_path ou --input-dir")

    # Decision mode IA vs mock
    has_anthropic = bool(os.getenv("ANTHROPIC_API_KEY"))
    use_mock = args.force_mock or args.skip_ai or not has_anthropic

    if not has_anthropic and not args.skip_ai:
        logger.warning(
            "ANTHROPIC_API_KEY non definie : fallback sur mode mock (preview_dashboard). "
            "Pour analyser pour de vrai : ajouter la cle dans .env"
        )

    cost_tracker = CostTracker()

    # Etape 1 : source
    if args.input_dir:
        source_dir = Path(args.input_dir)
        logger.info(f"Source : dossier existant {source_dir}")
    else:
        logger.info(f"Extraction zip : {args.zip_path} -> {args.extract_to}")
        source_dir = extract_zip(args.zip_path, args.extract_to)

    # Etape 1b : extraire recursivement les zips imbriques (WhatsApp sous-chats)
    nested = extract_nested_zips(source_dir)
    if nested > 0:
        logger.info(f"{nested} zip(s) imbrique(s) extrait(s)")

    # Etape 2 : listing
    files = list_files(source_dir)
    inventory = summarize_inventory(files)
    logger.info(f"Inventaire : {inventory['total_files']} fichiers, {inventory['total_mb']} Mo")
    for kind, count in sorted(inventory["by_kind"].items(), key=lambda kv: -kv[1]):
        logger.info(f"  {kind:>8} : {count}")

    # Etape 2b : fenetre temporelle (48h par defaut)
    since_dt = None
    if args.window_hours is not None:
        since_dt = datetime.now() - timedelta(hours=args.window_hours)
    elif args.since:
        try:
            since_dt = datetime.fromisoformat(args.since)
        except Exception:
            logger.warning(f"--since invalide ({args.since}), ignore.")

    # Etape 2c : PRE-filtre fichiers dont le nom contient une date trop ancienne
    # (crucial pour ne pas transcrire/vision tous les fichiers si on veut juste 48h)
    if since_dt is not None:
        before_files = len(files)
        files = filter_files_by_filename_date(files, since=since_dt)
        logger.info(
            f"Pre-filtre par nom de fichier >= {since_dt.date()} : "
            f"{len(files)} / {before_files} fichiers conserves"
        )

    # Etape 3 : normalisation
    logger.info("Normalisation en observations...")
    observations = normalize_all(files, verbose=False)
    logger.info(f"{len(observations)} observations produites.")

    window_info = {}
    # Etape 3b : fenetre prioritaire (48h) + contexte anterieur.
    # Se concentrer sur 48h ne veut pas dire ignorer le reste : les messages et mails plus
    # anciens restent visibles du LLM, marques "contexte", pour retrouver engagements,
    # regles et echeances encore ouverts. Seuls les medias anciens sont ecartes (cout).
    if since_dt is not None:
        before = len(observations)
        recent = filter_recent(observations, since=since_dt)
        recent_ids = {o.obs_id for o in recent}
        context_since = since_dt - timedelta(days=args.context_days)
        context = [
            o for o in filter_recent(observations, since=context_since)
            if o.obs_id not in recent_ids and o.source_type in {"whatsapp", "email", "text", "audio"}
        ]
        for o in context:
            o.meta["window"] = "contexte"
        observations = context + recent
        window_info = {
            "since": since_dt.isoformat(timespec="minutes"),
            "recent": len(recent),
            "context": len(context),
            "context_days": args.context_days,
        }
        logger.info(
            f"Fenetre >= {since_dt.isoformat()} : {len(recent)} observations prioritaires, "
            f"{len(context)} de contexte ({args.context_days} j), sur {before}"
        )

    save_observations_json(observations, args.observations_out)

    # Etape 3c : historique. Les observations sont en base ; on sait lesquelles sont nouvelles.
    from src.db import (
        known_observation_ids, start_run, finish_run, store_observations, record_task_history, item_hash,
    )
    from src.normalization import _parse_any_timestamp
    known_ids = known_observation_ids()
    new_obs = [o for o in observations if o.obs_id not in known_ids]
    from src.queries import is_small_talk
    chatter = [o for o in new_obs if o.source_type == "whatsapp" and is_small_talk(o.text)]
    substantive_new = [o for o in new_obs if o not in chatter]
    previous = None
    if Path(args.analysis_out).exists():
        try:
            previous = json.loads(Path(args.analysis_out).read_text(encoding="utf-8"))
        except Exception:
            previous = None
    has_previous = bool(previous and previous.get("items") and all(i.get("task_id") for i in previous["items"]))
    if use_mock:
        mode = "sans_ia"
    elif has_previous and not substantive_new and not args.full:
        mode = "reutilisee"
    elif has_previous and known_ids and len(new_obs) < len(observations) and not args.full:
        mode = "incrementale"
    else:
        mode = "complete"
    logger.info(
        f"Historique : {len(new_obs)} observation(s) nouvelle(s) dont {len(chatter)} simple(s) salutation(s), "
        f"{len(observations) - len(new_obs)} deja lue(s). "
        f"Analyse {mode}."
    )
    run_id = start_run(mode, args.as_of, len(observations), len(new_obs))
    reuse = mode == "reutilisee"

    # Etape 4 : analyse IA ou mock
    # Chaine de fallback : Anthropic SDK + Sonnet 5.5 (primaire)
    #                  -> LangChain + Haiku 5.5 (fallback moins cher / plus rapide)
    #                  -> mock dynamique a base de regles (ultime)
    from src.mock_analysis import build_mock_items

    if reuse:
        logger.info("Rien de nouveau depuis la derniere analyse : resultat reutilise, aucun appel IA.")
        analysis_result = previous
        analysis_result.pop("usage", None)
    elif mode == "incrementale":
        from src.analysis import analyze
        logger.info(f"Analyse incrementale : l'IA recoit {len(substantive_new)} nouvelle(s) observation(s) et {len(previous['items'])} taches existantes.")
        analysis_result = analyze(
            substantive_new, cost_tracker=cost_tracker, as_of=args.as_of,
            previous_tasks=previous["items"], extra_known_ids=known_ids,
            known_lexicon=[{"kind": e["kind"], "value": e["value"]} for e in __import__("src.queries", fromlist=["lexicon"]).lexicon()],
        )
        for key in ("window", "cross_check_report"):
            analysis_result.setdefault(key, previous.get(key))
        # Le rapport de securite s'additionne : un message suspect deja repere reste signale.
        prev_sec = previous.get("security_report") or {}
        new_sec = analysis_result.get("security_report") or {}
        flagged = sorted(set(prev_sec.get("flagged_sources", [])) | set(new_sec.get("flagged_sources", [])))
        analysis_result["security_report"] = {
            "injection_signals": len(flagged),
            "flagged_sources": flagged,
            "secrets_redacted": prev_sec.get("secrets_redacted", 0) + new_sec.get("secrets_redacted", 0),
            "total_observations_scanned": prev_sec.get("total_observations_scanned", 0) + new_sec.get("total_observations_scanned", 0),
        }
        if not analysis_result.get("headlines"):
            analysis_result["headlines"] = previous.get("headlines", [])
    elif use_mock:
        logger.info("Mode MOCK DYNAMIQUE : regles keywords sur les observations reelles.")
        analysis_result = build_mock_items(observations, pivot=since_dt)
    else:
        from src.analysis import analyze
        from src.analysis_langchain import analyze_fallback
        logger.info("Analyse IA via Claude Sonnet 5.5 (Anthropic SDK direct)...")
        try:
            analysis_result = analyze(observations, cost_tracker=cost_tracker, as_of=args.as_of)
        except Exception as e:
            logger.warning(f"Erreur Sonnet, tentative fallback LangChain Haiku : {e}")
            analysis_result = analyze_fallback(observations, cost_tracker=cost_tracker)
            if analysis_result is None:
                logger.error("Fallback LangChain indisponible, bascule sur mock dynamique")
                analysis_result = build_mock_items(observations, pivot=since_dt)
                analysis_result["briefing"] = (
                    f"[FALLBACK MOCK suite 2 echecs IA] {analysis_result['briefing']}"
                )

    # Garde-fou : une analyse sans aucune tache ne remplace jamais la precedente.
    if not analysis_result.get("items") and not use_mock:
        logger.error("Analyse vide : rien n'est ecrit, l'analyse precedente est conservee.")
        sys.exit(1)
    if Path(args.analysis_out).exists() and not reuse:
        import shutil
        shutil.copyfile(args.analysis_out, str(args.analysis_out) + ".bak")

    # Etape 4b : cross-check code-side (double bookings, etc.)
    # Insertion systematique en tete : la detection code est deterministe, elle prime.
    try:
        from src.cross_check import detect_double_bookings, booking_conflicts_as_items
        planning_csvs = [f for f in files if f.kind == "data" and "reservation" in f.path.name.lower()]
        if planning_csvs:
            conflicts = detect_double_bookings(planning_csvs[0].path)
            if conflicts:
                from src.cross_check import merge_booking_conflicts
                analysis_result["items"] = merge_booking_conflicts(
                    analysis_result.get("items", []), conflicts
                )
                logger.info(f"Cross-check code : {len(conflicts)} double booking(s) confirme(s) par le controle du planning")
                from dataclasses import asdict as _asdict
                analysis_result["cross_check_report"] = {
                    "double_bookings": len(conflicts),
                    "conflicts": [_asdict(c) for c in conflicts],
                }
    except Exception as e:
        logger.warning(f"Cross-check code echoue : {e}")

    # Identifiant stable par tache, puis historique de ce que cette analyse a change.
    for item in analysis_result["items"]:
        if not item.get("task_id"):
            item["task_id"] = item_hash(item["title"], item.get("ai_category") or item["category"])
    previous_by_id = {i["task_id"]: i for i in (previous or {}).get("items", []) if i.get("task_id")}
    store_observations(
        [{**asdict(o), "ts": (lambda d: d.isoformat() if d else None)(_parse_any_timestamp(o.timestamp))} for o in observations],
        run_id,
    )
    from src.queries import learn
    learned = learn(analysis_result.pop("lexicon", None) or [], run_id)
    if learned:
        logger.info(f"Lexique : {learned} entree(s) apprise(s) (noms, logements, expressions)")
    changes = record_task_history(run_id, analysis_result["items"], previous_by_id)
    finish_run(run_id, len(analysis_result["items"]), analysis_result.get("usage"),
               note=", ".join(f"{v} {k}" for k, v in changes.items() if v))
    logger.info(f"Analyse n°{run_id} ({mode}) : " + ", ".join(f"{v} {k}(s)" for k, v in changes.items() if v))
    analysis_result["run"] = {"id": run_id, "mode": mode, "new_observations": len(new_obs), "changes": changes}
    analysis_result["new_observation_ids"] = [o.obs_id for o in new_obs] if known_ids else []
    stamps = [d for d in (_parse_any_timestamp(o.timestamp) for o in observations if o.source_type in {"whatsapp", "email"}) if d]
    if stamps:
        analysis_result["data_until"] = max(stamps).isoformat(timespec="minutes")
    analysis_result["window"] = window_info or analysis_result.get("window", {})
    analysis_result["as_of"] = args.as_of or datetime.now().isoformat(timespec="minutes")
    try:
        from src.cross_check import day_schedule
        planning = [f for f in files if f.kind == "data" and "reservation" in f.path.name.lower()]
        if planning:
            analysis_result["day"] = day_schedule(
                planning[0].path, datetime.fromisoformat(analysis_result["as_of"])
            )
    except Exception as e:
        logger.warning(f"Planning du jour indisponible : {e}")
    Path(args.analysis_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.analysis_out).write_text(
        json.dumps(analysis_result, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Etape 5 : enrichissement avec statut DB (fait/en cours)
    init_db()
    items = enrich_items_with_status(analysis_result.get("items", []))
    analysis_result["items"] = items

    # Etape 6 : rendu
    observations_index = {o.obs_id: asdict(o) for o in observations}
    output_path = render_dashboard(
        analysis_result=analysis_result,
        observations_index=observations_index,
        output_path=args.output,
    )
    logger.info(f"Dashboard genere : {output_path}")

    # Etape 7 : cout
    cost_summary = cost_tracker.summary()
    if cost_summary["calls"] > 0:
        logger.info(f"Cout total : ${cost_summary['total_usd']:.4f} USD "
                    f"(~{cost_summary['total_mga_approx']} MGA) sur {cost_summary['calls']} appels")

    print(f"\nOuvre {output_path} dans ton navigateur, ou lance 'python app.py' pour le mode interactif.")


if __name__ == "__main__":
    main()
