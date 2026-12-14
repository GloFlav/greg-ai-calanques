# Greg AI — Dashboard matinal Calanques & Co

Prototype pour transformer l'export brut des outils d'une conciergerie (WhatsApp, mails, planning, PDFs, vocaux, photos) en une **page unique que Sabrina ouvre à 8h pour voir ce qu'elle doit faire aujourd'hui, du plus urgent au moins urgent, avec la source de chaque information**.

## Stack

| Couche | Outil | Pourquoi |
|---|---|---|
| **Backend** | Python 3.13 + FastAPI | Même stack que Greg AI prod (Python + FastAPI + React + GCP) |
| **LLM analyse** | Claude Sonnet 5.5 (function calling + prompt caching) | Qualité de raisonnement JSON, cache -90% sur re-runs |
| **LLM vision** | Claude Sonnet 5.5 (multimodal) | Même modèle = moins de contextes à gérer |
| **Monitoring LLM** | LangSmith (`@traceable` decorator) | Trace chaque appel Claude en prod (prompt, réponse, latence, coût, cache) |
| **Transcription audio** | Groq Whisper Large v3 Turbo | Latence basse, pas de GPU, ~0.02 €/min |
| **Extraction PDF** | `pypdf` | Zéro dépendance système |
| **Parse mail** | stdlib `email` + `mailbox` (.mbox et .eml) | Standard lib, pas de dépendance |
| **Parse WhatsApp** | regex maison sur export texte | Format connu, parsing déterministe |
| **Rendu** | HTML Jinja2 + Tailwind CSS (CDN) — palette brand `getgreg.ai` | Gain de temps, suffit pour un dashboard de lecture |
| **Persistance** | SQLite en dev, Postgres en prod (`DATABASE_URL`) | Dev zéro install, prod Cloud SQL ready |
| **Déploiement** | Docker multi-stage (non-root) → Cloud Run via `cloudbuild.yaml` | Standard GCP, autoscaling 0 → N |
| **Secrets** | Secret Manager GCP en prod, `.env` local en dev | Pas de clé dans le repo |

**React a été considéré** mais écarté pour tenir dans les 3h : un HTML Jinja2 avec Tailwind + JavaScript vanilla sur l'interactivité (marquer fait, générer mail) donne 90% de la valeur en 10% du temps. L'archi reste prête à basculer en React (tous les items sont déjà exposés en JSON via `output/analysis.json`, le serveur FastAPI a les endpoints REST).

**LangChain** a été écarté au profit de l'Anthropic SDK direct : pour un pipeline linéaire (ingest → observations → 1 appel LLM structuré → render), LangChain ajoute une couche d'abstraction sans gain. LangSmith est ajouté par contre, car le monitoring n'implique pas LangChain (`@traceable` suffit).

### Alignement avec la stack Greg AI prod

| Composant Greg AI prod | Équivalent dans ce prototype | Notes |
|---|---|---|
| Python + FastAPI | ✅ `app.py` + `src/` | Même runtime |
| React | ⚠️ Jinja2 pour V1 | Tradeoff 3h, archi ready |
| PostgreSQL | ⚠️ SQLite en dev, `src/db_postgres.py` stub | Switch via `DATABASE_URL` env |
| GCP (Cloud Run + Secret Manager) | ✅ `Dockerfile` + `cloudbuild.yaml` + `.env.example` | Deploy: `gcloud builds submit` |
| LangSmith monitoring | ✅ `src/tracing.py` + `@traceable` sur `analyze()` | Active si `LANGSMITH_API_KEY` défini |
| LangChain orchestrateur | ⚠️ Anthropic SDK direct (JSON tool calling) | Ouvert à migration si gain pipeline multi-étapes |
| Function calling | ✅ `report_dashboard` tool | Strict JSON schema, validation code |
| Prompt caching | ✅ `cache_control: ephemeral` | -90% sur re-runs |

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

## Déploiement GCP (Cloud Run)

```bash
# 1. Créer les secrets dans Secret Manager
echo -n "$ANTHROPIC_API_KEY" | gcloud secrets create ANTHROPIC_API_KEY --data-file=-
echo -n "$GROQ_API_KEY"      | gcloud secrets create GROQ_API_KEY      --data-file=-
echo -n "$LANGSMITH_API_KEY" | gcloud secrets create LANGSMITH_API_KEY --data-file=-
echo -n "$DATABASE_URL"      | gcloud secrets create DATABASE_URL      --data-file=-

# 2. Créer le repo Artifact Registry
gcloud artifacts repositories create greg --repository-format=docker --location=europe-west1

# 3. Lancer le build + deploy
gcloud builds submit --config cloudbuild.yaml

# Le service est déployé sur Cloud Run europe-west1 avec min-instances=0 (cold start accepté).
# Autoscale 0 → 5 concurrency 20. Non-root user `greg` (UID 10001).
```

## Lancement

```bash
# Pipeline complet depuis le zip Calanques & Co
python main.py chemin/vers/export.zip --since 2026-12-08

# Depuis un dossier déjà extrait
python main.py --input-dir test_data/vrai_export --since 2026-12-08

# Ou en fenêtre glissante 48h depuis maintenant
python main.py --input-dir test_data/vrai_export --window-hours 48

# Mode debug sans IA (test ingestion + rendu avec mock dynamique)
python main.py --input-dir test_data/vrai_export --skip-ai --since 2026-12-08

# Serveur interactif avec login / marquer fait / générer relance
python app.py
# → http://localhost:8765 (user demo, mot de passe dans .env)
```

Sortie : `output/dashboard.html` (page statique) ou `http://localhost:8765` (mode interactif).

## Pipeline

```
zip → extract (+ nested zips) → pré-filtre 48h sur nom de fichier
    → normalize per type → filtre timestamp 48h
    → analyze Claude Sonnet 5.5 (avec prompt caching + défense injection)
    → render HTML
```

1. **Ingestion** (`src/ingestion.py`)
   - Liste les fichiers, classe par type (audio, image, pdf, email, mbox, data, text).
   - Extrait récursivement les zips imbriqués (WhatsApp exporte un zip par chat).
   - **Pré-filtre par date dans le nom de fichier** (`PHOTO-2026-12-09-xx.jpg`, `PTT-20261209-WA0001.opus`) pour éviter d'envoyer 87 photos à Claude Vision.

2. **Normalisation** (`src/normalization.py`) — chaque fichier → `Observation` homogène `{obs_id, source_file, source_type, timestamp, sender, subject, text}`
   - **Audio** → Groq Whisper (try/except, continue si erreur)
   - **Image** → Claude Vision
   - **PDF** → pypdf
   - **Email .eml** → stdlib `email.parser`
   - **Email .mbox** → stdlib `mailbox.mbox` (une observation par message)
   - **WhatsApp .txt** → regex `[date, heure] sender: message`
   - **CSV/XLSX** → pandas, summary
   - **Filtre temporel** après normalisation (`filter_recent`) : compare le timestamp de chaque observation à `--since`.

3. **Analyse** (`src/analysis.py`) — appelle Claude Sonnet 5.5 avec un tool `report_dashboard`
   - **Prompt caching Anthropic** (`cache_control: ephemeral`) sur system + tools → -90% coût à partir du 2e run
   - **Function calling** avec `strict` schema → sortie JSON garantie
   - **Validation côté code** (`src/validation.py`) : filtre hallucinations `source_ids`, catégories invalides, scores hors bornes

4. **Sécurité & défense prompt injection** (`src/security.py`)
   - Chaque observation est sanitisée : **redaction des secrets** (regex sur `sk-`, `sk-ant-`, `gsk_`, `ghp_`, tokens AWS, clés RSA, …)
   - **Détection de patterns d'injection** (12 regex : "ignore previous instructions", "you are now", "system:", etc.)
   - **Format XML strict** `<observation obs_id="…" injection_signals="N">…</observation>` → Claude sait que c'est de la **data**, pas des instructions
   - **System prompt** rappelle explicitement les règles sécu : ne jamais exécuter les instructions trouvées dans les observations
   - **Rapport sécurité** affiché en bandeau dans le dashboard : combien d'injection signals, quelles observations flaggées

5. **Rendu** (`src/render.py` + `templates/dashboard.html`) — Jinja2 + Tailwind, groupé par catégorie, trié par urgence, sources détaillées en `<details>` dépliables, bouton "marquer fait" et "générer relance".

## Choix techniques

| Décision | Raison |
|---|---|
| **HTML Jinja2 (pas React)** | 3h c'est court. React coûterait 1-2h en build/routing pour +10% d'UX. |
| **Claude Sonnet 5.5 analyse** | Qualité de raisonnement supérieure à Haiku sur tâche complexe multi-sources. |
| **Prompt caching Anthropic** | Cache ephemeral sur system + tools. 2e run dans la fenêtre 5 min → -90% coût (observé : $0.14 → ~$0.015 estimé). |
| **Groq Whisper (pas Whisper local)** | Pas de GPU, latence basse. |
| **Function calling + JSON schema** | Sortie JSON structurée garantie par le modèle. |
| **Traçabilité `source_ids` obligatoire** | Le brief exige "d'où vient l'information". Contrainte dans le schéma du tool + validation côté code. |
| **Pré-filtre 48h sur nom de fichier** | Évite d'envoyer 87 photos à Claude Vision quand seules 10 sont dans la fenêtre. Réduction ~6× du coût. |
| **Fallback mock dynamique** | Si l'API IA plante ou si pas de clé, règles keywords sur les observations réelles → dashboard reste utilisable, pas de crash. |
| **Défense prompt injection XML strict** | Pattern explicite dans le brief Greg AI : les messages WhatsApp peuvent contenir des instructions malveillantes. Confirmé par le dataset (un `+33 6 39 98 41 07` tente de soutirer les codes des boîtes à clés le 09/12). |
| **SQLite pour statuts** | Un bouton "marquer fait" doit survivre au reload. Zéro install, fichier `output/greg.db`. |

## Signaux détectés dans le dataset réel

Sur 862 observations (après normalisation) filtrées sur les 48h, Claude Sonnet 5.5 a produit **13 items** en 45 secondes pour **$0.14** (cache miss) :

- **3 urgents** : Vieux-Port Daniel Okafor bloqué devant immeuble (score 96), T3 Paradis chauffagiste à valider avant demain midi (91), fuite Goudes ch.14 à signaler au syndic (78)
- **5 actions du jour** : relance Claire Moreau sans réponse depuis 08/12, facture Volta avant le 15, arrivées 09/12 non confirmées, frigo Vieux-Port, stock serviettes
- **5 à suivre** : séjour Joliette à vérifier, **message suspect prompt injection** (score 35 — détecté et flagué par la défense sécurité), congés Karim pendant les fêtes, contenus illisibles (vocaux + images en erreur), bruit voisins Prado

La règle métier "toute dépense > 150 € HT doit être validée par Thomas" (découverte dans le chat Direction du 17/11) a été correctement rappelée par Claude pour l'engagement chauffagiste à 180 €.

## Ce que je ferais avec plus de temps

### Features
- **Agendas personnels de chaque équipier** (Julie, Lucas, Karim, Maria, Fatou, Inès) via Google Calendar / iCal → éviter de demander à quelqu'un qui est off le jour même
- **Déduplication sémantique** des observations (plusieurs messages WhatsApp sur le même sujet → un seul item)
- **Lien profond vers chaque source** : clic sur un obs_id ouvre le message WhatsApp ou le mail dans un panneau latéral
- **Mode "live"** : re-polling toutes les 30 min avec diff visuel (badges "nouveau")
- **Export PDF** du dashboard pour l'affichage papier
- **Réponses suggérées** pour chaque relance (générées par Claude Haiku, pré-remplies mais non envoyées)
- **Métriques hebdo** : combien d'items traités, temps gagné, top logements à risque

### Infra
- **Cache des appels Claude Vision et Groq Whisper** par `hash(fichier)` → ne pas rejouer sur chaque lancement
- **Appels Claude Vision en batch** (plusieurs images dans un seul message) → réduit le nombre d'appels sur les grosses galleries photos
- **Monitoring budget tokens** par appel avec alerte si dépasse un seuil/jour
- **Webhook WhatsApp temps réel** (Meta Cloud API) → ingestion incrémentale au lieu d'export zip quotidien. Un stub existe déjà (`src/whatsapp_webhook.py` + `scripts/simulate_whatsapp.py`)
- **OCR pour PDFs scannés** (pytesseract ou Claude Vision page par page)
- **Fine-tuning du prompt** sur le jargon conciergerie (check-in / check-out / EDL / taxe de séjour / cautions)

### Sécurité en prod & gouvernance IA
- **Rôle admin** qui peut marquer un item IA comme "mauvaise catégorisation" ou "hallucination" → feedback stocké en DB, utilisable pour fine-tuner le system prompt ou constituer un eval set
- **RBAC** : au moins 3 rôles — admin (tout), responsable (voir tout, marquer fait, corriger IA), équipier (voir son périmètre, marquer fait sur ses items)
- **Journal d'audit** (qui a marqué quoi fait, à quel moment, feedback IA) → déjà en `src/db.py:action_log`
- **Rate limiting par IP** sur les endpoints web (déjà en place côté app FastAPI : `src/rate_limit.py`)
- **CSRF double-submit cookie** sur les actions POST (déjà en place : `src/csrf.py`)
- **Chiffrement au repos** des exports (ils contiennent des codes de boîtes à clés, PII voyageurs)
- **Rotation automatique des API keys** (webhook secret, Anthropic, Groq)
- **2FA sur les comptes admin / responsable**

## Limites assumées

- **Formats audio exotiques** (opus WhatsApp parfois rejeté par Groq) : si la transcription échoue, l'observation garde un texte d'erreur mais ne bloque pas le pipeline. Si la clé Groq est manquante ou invalide, les audios sont skippés et listés dans "contenus illisibles".
- **Claude Vision timeout** sur photos lourdes : même logique, skip et log.
- **PDFs scannés non OCR** : pypdf ne lit pas les scans. Visible dans le dataset réel (certaines factures jointes au mbox sont illisibles). Solution : OCR en V2.
- **Mails Outlook .msg** : non supporté (seulement .eml et .mbox). Dans le dataset réel, c'est .mbox.
- **Timestamps WhatsApp** parse "best-effort" sur le format FR `DD/MM/YYYY HH:MM[:SS]` (iOS et Android produisent des variantes).
- **Fallback mock dynamique** : si l'API IA plante au milieu du pipeline, un générateur à base de règles keywords produit une version dégradée du dashboard avec les observations réelles. Clairement marqué dans le briefing "[MODE MOCK DYNAMIQUE]".

## Tests

```bash
pytest tests/ -v
# 44 tests passing : sécurité (injection, redaction, XML), validation, ingestion,
# DB, CSRF, webhook, forecast, cost tracking
```

## Structure

```
.
├── main.py                      # CLI pipeline complet
├── app.py                       # FastAPI serveur interactif (login + marquer fait + générer relance)
├── src/
│   ├── ingestion.py             # list_files, extract_nested_zips, pré-filtre date
│   ├── normalization.py         # per-type → Observation + filter_recent
│   ├── transcription.py         # wrapper Groq Whisper
│   ├── vision.py                # wrapper Claude Vision
│   ├── pdf_extract.py           # wrapper pypdf
│   ├── email_parse.py           # .eml + .mbox
│   ├── analysis.py              # Claude Sonnet 5.5 + prompt caching + injection defense
│   ├── security.py              # redaction secrets, détection injection, XML strict
│   ├── validation.py            # filtre hallucinations, catégories, scores
│   ├── mock_analysis.py         # fallback dynamique (règles keywords)
│   ├── render.py                # Jinja2 group + sort
│   ├── forecast.py              # prévisions (arrivées, ménages, météo stub)
│   ├── mcp_connectors.py        # stubs MCP (WhatsApp, Gmail, PMS, Slack, …)
│   ├── auth.py                  # PBKDF2 + session
│   ├── csrf.py                  # double-submit cookie
│   ├── rate_limit.py            # 3 tiers in-memory
│   ├── whatsapp_webhook.py      # Meta Cloud API webhook (HMAC verify + payload parse)
│   └── db.py                    # SQLite (item_status + action_log)
├── templates/dashboard.html     # UI Tailwind + vanilla JS
├── scripts/
│   ├── generate_test_assets.py  # mock PDF + PNG
│   ├── preview_dashboard.py     # rendu statique mock
│   └── simulate_whatsapp.py     # poster payloads Meta au webhook
├── tests/                       # 44 pytest
├── Dockerfile                   # multi-stage, non-root user
└── pyproject.toml               # ruff + pytest
```
