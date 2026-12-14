# Greg AI — Dashboard matinal Calanques & Co

Pipeline qui transforme l'export brut des outils d'une conciergerie (WhatsApp, mails, planning, PDFs, vocaux, photos) en une **page unique que Sabrina ouvre à 8h pour voir ce qu'elle doit faire aujourd'hui, du plus urgent au moins urgent, avec la source de chaque information**.

## Stack

| Couche | Outil |
|---|---|
| Backend | Python 3.13 + FastAPI |
| LLM analyse + vision | Claude Sonnet 5.5 (function calling + prompt caching) |
| Monitoring LLM | LangSmith (`@traceable`) |
| Transcription audio | Groq Whisper Large v3 Turbo |
| Extraction PDF | `pypdf` |
| Parse mail | stdlib `email` + `mailbox` (.eml et .mbox) |
| Parse WhatsApp | regex sur export texte |
| Rendu | HTML Jinja2 + Tailwind, palette brand `getgreg.ai` |
| Persistance | SQLite en dev, Postgres en prod (`DATABASE_URL`) |
| Déploiement | Docker multi-stage (non-root) → Cloud Run via `cloudbuild.yaml` |
| Secrets | Secret Manager GCP en prod, `.env` local en dev |

## Installation

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Remplir les clés :
# - ANTHROPIC_API_KEY (obligatoire)    https://console.anthropic.com/settings/keys
# - GROQ_API_KEY     (recommandé)      https://console.groq.com/keys
# - LANGSMITH_API_KEY (optionnel)      https://smith.langchain.com
```

## Lancement

```bash
# Pipeline complet depuis le zip Calanques & Co
python main.py chemin/vers/export.zip --since 2026-12-08

# Depuis un dossier déjà extrait
python main.py --input-dir test_data/vrai_export --since 2026-12-08

# Fenêtre glissante 48h
python main.py --input-dir test_data/vrai_export --window-hours 48

# Mode debug sans IA (test ingestion + rendu avec mock dynamique)
python main.py --input-dir test_data/vrai_export --skip-ai --since 2026-12-08

# Serveur interactif avec login / marquer fait / générer relance
python app.py
# -> http://localhost:8765
```

Sortie : `output/dashboard.html` ou `http://localhost:8765` (mode interactif).

## Pipeline

```
zip -> extract (+ nested zips) -> pre-filtre 48h sur nom de fichier
    -> normalize per type -> filtre timestamp 48h
    -> analyze Claude Sonnet 5.5 (prompt caching + injection defense)
    -> render HTML
```

1. **Ingestion** (`src/ingestion.py`) : classification par type, extraction récursive des zips WhatsApp imbriqués, pré-filtre par date dans le nom de fichier (ex: `PHOTO-2026-12-09-xx.jpg`).

2. **Normalisation** (`src/normalization.py`) : chaque fichier → `Observation` homogène `{obs_id, source_file, source_type, timestamp, sender, subject, text}`
   - Audio → Groq Whisper
   - Image → Claude Vision
   - PDF → pypdf
   - Email `.eml` → `email.parser`
   - Email `.mbox` → `mailbox.mbox` (une observation par message)
   - WhatsApp `.txt` → regex `[date, heure] sender: message`
   - CSV/XLSX → pandas summary
   - Filtre temporel final sur le timestamp extrait.

3. **Analyse** (`src/analysis.py`) : Claude Sonnet 5.5 avec tool `report_dashboard` (strict JSON schema). Prompt caching Anthropic (`cache_control: ephemeral`) sur system + tools → -90% coût à partir du 2e run. Validation côté code : filtre hallucinations `source_ids`, catégories invalides, scores hors bornes.

4. **Sécurité** (`src/security.py`) : redaction des secrets (regex `sk-ant-`, `gsk_`, `ghp_`, tokens AWS, clés RSA), détection de patterns d'injection (12 regex : "ignore previous instructions", "you are now", "system:", etc.), format XML strict `<observation obs_id="…" injection_signals="N">…</observation>`. System prompt rappelle les règles sécu. Rapport sécurité affiché dans le dashboard.

5. **RBAC** (`src/rbac.py`) : 4 rôles — admin (Thomas, valide > 150 € HT, peut flaguer un item IA), responsable (Sabrina, tout opérationnel), équipier (voit ses items + urgents), propriétaire (voit son scope de logements). Filtre `filter_items_for_viewer` appliqué au render.

6. **Rendu** (`src/render.py` + `templates/dashboard.html`) : Jinja2 + Tailwind, palette brand `getgreg.ai`, groupé par catégorie, trié par urgence, sources détaillées en `<details>` dépliables, bouton "marquer fait" et "générer relance".

7. **Observabilité** (`src/tracing.py`) : décorateur `@traceable` sur `analyze()`. Si `LANGSMITH_API_KEY` défini, chaque appel Claude est tracé (prompt, réponse, latence, coût, cache). Sinon no-op.

## Règles métier codées dans le prompt

Déduites du dataset réel et explicitement rappelées au modèle :

1. Dépense > 150 € HT → validation Thomas obligatoire avant engagement (règle établie le 17/11).
2. Dégât des eaux → prévenir le syndic AVANT d'engager un plombier (assurance).
3. Arrivée anticipée (avant 13h) → accord Sabrina, ménage doit être passé.
4. Famille avec bébé/enfant → vérifier lit parapluie, chauffage.
5. Avis 2 étoiles ou plainte → urgent + photo après ménage exigée.
6. Client bloqué (pas de code, serrure HS) → urgence absolue, call immédiat.
7. Message depuis numéro inconnu demandant codes/mots de passe → item "suivi" avec titre "message suspect à vérifier", score faible.

## Signaux détectés dans le dataset réel

Sur 862 observations (après normalisation) filtrées sur les 48h, Claude Sonnet 5.5 produit **13 items** en ~45 secondes pour **$0.14** (cache miss). Exemples :

- Daniel Okafor bloqué devant Vieux-Port (urgent, 96/100)
- Chauffagiste T3 Paradis à valider avant demain midi — règle 150 € HT rappelée (urgent, 91)
- Fuite Goudes ch.14 — syndic avant plombier (urgent, 78)
- Relance Claire Moreau (bébé 8 mois) sans réponse depuis 08/12 (action, 74)
- Facture Volta avant le 15 — Karim pas répondu (action, 68)
- Message suspect prompt injection — détecté et flagué (suivi, 35)

## Déploiement GCP (Cloud Run)

```bash
# 1. Secrets dans Secret Manager
echo -n "$ANTHROPIC_API_KEY" | gcloud secrets create ANTHROPIC_API_KEY --data-file=-
echo -n "$GROQ_API_KEY"      | gcloud secrets create GROQ_API_KEY      --data-file=-
echo -n "$LANGSMITH_API_KEY" | gcloud secrets create LANGSMITH_API_KEY --data-file=-
echo -n "$DATABASE_URL"      | gcloud secrets create DATABASE_URL      --data-file=-

# 2. Repo Artifact Registry
gcloud artifacts repositories create greg --repository-format=docker --location=europe-west1

# 3. Build + deploy
gcloud builds submit --config cloudbuild.yaml
```

Service déployé sur Cloud Run europe-west1, min-instances 0, max 5, concurrency 20, non-root user `greg`.

## Documentation complémentaire

- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — chaque module, son rôle, ses I/O, le flux de données
- [`ROADMAP.md`](./ROADMAP.md) — V1 livré, V2 prochaines étapes, V3 vision

## Tests

```bash
pytest tests/ -v
# 44 tests passing : securite (injection, redaction, XML), validation, ingestion,
# DB, CSRF, webhook, forecast, cost tracking
```

## Structure

```
.
├── main.py                      # CLI pipeline complet
├── app.py                       # FastAPI serveur interactif
├── cloudbuild.yaml              # Deploy Cloud Run
├── Dockerfile                   # Multi-stage non-root
├── src/
│   ├── ingestion.py             # list_files, nested zip, pre-filtre date
│   ├── normalization.py         # per-type -> Observation + filter_recent
│   ├── transcription.py         # Groq Whisper
│   ├── vision.py                # Claude Vision
│   ├── pdf_extract.py           # pypdf
│   ├── email_parse.py           # .eml + .mbox
│   ├── analysis.py              # Claude Sonnet 5.5 + @traceable
│   ├── tracing.py               # LangSmith instrumentation
│   ├── security.py              # redaction + injection detection + XML
│   ├── validation.py            # filtre hallucinations
│   ├── mock_analysis.py         # fallback keyword rules
│   ├── render.py                # Jinja2
│   ├── rbac.py                  # 4 roles + filter_items_for_viewer
│   ├── forecast.py              # previsions
│   ├── mcp_connectors.py        # stubs MCP
│   ├── auth.py                  # PBKDF2 + session
│   ├── csrf.py                  # double-submit cookie
│   ├── rate_limit.py            # 3 tiers
│   ├── whatsapp_webhook.py      # Meta Cloud API webhook
│   ├── db.py                    # SQLite
│   └── db_postgres.py           # schema Cloud SQL
├── templates/dashboard.html
├── scripts/
│   ├── generate_test_assets.py
│   ├── preview_dashboard.py
│   └── simulate_whatsapp.py
├── tests/                       # 44 pytest
└── pyproject.toml
```

## Limites assumées

- Formats audio exotiques (opus WhatsApp parfois rejeté par Groq) : skip + log, listés dans "contenus illisibles".
- PDFs scannés : pypdf ne lit pas les scans.
- Mails Outlook `.msg` : non supporté (`.eml` + `.mbox` uniquement).
- Timestamps WhatsApp parse best-effort sur le format FR.
- Fallback mock dynamique si l'API IA plante au milieu du pipeline (règles keywords sur observations réelles, clairement marqué dans le briefing).

## Ce que je ferais avec plus de temps

### Features
- Agendas personnels de chaque équipier (Julie, Lucas, Karim, Maria, Fatou, Inès) via Google Calendar / iCal
- Déduplication sémantique des observations (plusieurs messages WhatsApp sur le même sujet → un seul item)
- Lien profond vers chaque source (clic sur `obs_id` ouvre le message WhatsApp / mail)
- Mode live : re-polling toutes les 30 min avec diff visuel
- Export PDF du dashboard pour affichage papier
- Réponses suggérées pré-remplies (Claude Haiku) non envoyées

### Infra
- Cache Claude Vision et Groq Whisper par `hash(fichier)`
- Appels Claude Vision en batch pour les grosses galleries
- Monitoring budget tokens avec alerte seuil/jour
- OCR pour PDFs scannés (pytesseract ou Claude Vision page par page)
- Fine-tuning du prompt sur le jargon conciergerie (EDL, taxe de séjour, cautions)

### Sécurité & gouvernance IA
- Table `ai_feedback` déjà schema-ready (`src/db_postgres.py`) : l'admin marque un item comme hallucination / mauvaise catégorie → sert d'eval set
- Chiffrement au repos des exports (codes de boîtes à clés, PII voyageurs)
- Rotation automatique des API keys
- 2FA sur comptes admin / responsable
