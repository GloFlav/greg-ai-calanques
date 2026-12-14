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
    parser.add_argument("--force", action="store_true", help="Relance l'IA meme si aucune observation n'est nouvelle.")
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
            if o.obs_id not in recent_ids and o.source_type in {"whatsapp", "email", "text"}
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

    # Etape 3c : memoire de lecture. On sait quelles observations ont deja ete vues,
    # et si rien n'a change depuis la derniere analyse on ne rappelle pas l'IA.
    import hashlib
    seen_path = Path(args.analysis_out).parent / "seen_observations.json"
    def _fp(o):
        return hashlib.sha256(f"{o.obs_id}|{o.timestamp}|{o.text}".encode("utf-8")).hexdigest()[:16]
    current = {_fp(o): o.obs_id for o in observations}
    try:
        seen = set(json.loads(seen_path.read_text(encoding="utf-8")))
    except Exception:
        seen = set()
    new_ids = [oid for fp, oid in current.items() if fp not in seen]
    logger.info(f"Memoire de lecture : {len(new_ids)} observation(s) nouvelle(s), {len(current) - len(new_ids)} deja lue(s)")
    previous = None
    if Path(args.analysis_out).exists():
        try:
            previous = json.loads(Path(args.analysis_out).read_text(encoding="utf-8"))
        except Exception:
            previous = None
    reuse = (
        previous is not None and previous.get("items") and not new_ids
        and previous.get("as_of") == (args.as_of or previous.get("as_of")) and not use_mock and not args.force
    )

    # Etape 4 : analyse IA ou mock
    # Chaine de fallback : Anthropic SDK + Sonnet 5.5 (primaire)
    #                  -> LangChain + Haiku 5.5 (fallback moins cher / plus rapide)
    #                  -> mock dynamique a base de regles (ultime)
    from src.mock_analysis import build_mock_items

    if reuse:
        logger.info("Rien de nouveau depuis la derniere analyse : resultat reutilise, aucun appel IA.")
        analysis_result = previous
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

    analysis_result["new_observation_ids"] = new_ids if seen else []
    seen_path.write_text(json.dumps(sorted(seen | set(current)), indent=0), encoding="utf-8")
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
