# Architecture

## Vue d'ensemble

Pipeline linéaire en 4 étapes, chaque étape a une responsabilité unique et produit une structure typée que l'étape suivante consomme.

```
zip Calanques & Co
   |
   v
[1. Ingestion]        -> liste de RawFile{path, ext, kind, size}
   |
   v
[2. Normalisation]    -> liste d'Observation{obs_id, source, timestamp, sender, text}
   |
   v
[3. Analyse IA]       -> analysis_result{briefing, items[], security_report}
   |
   v
[4. Rendu HTML]       -> dashboard.html + output/analysis.json
```

## Agents / modules

### 1. Ingestion (`src/ingestion.py`)

**Goal** : lister et classifier chaque fichier du zip. Pré-filtrer sur la fenêtre 48h via la date dans le nom de fichier (gain 6× sur les appels Vision).

**Input** : chemin d'un dossier ou d'un zip.
**Output** : `list[RawFile]` avec `kind` ∈ {audio, image, pdf, email, mbox, text, data, other}.

**Fonctions clés**
- `kind_of(ext)` : mappe extension → kind
- `extract_nested_zips(root)` : décompresse récursivement les zips imbriqués (WhatsApp exporte un zip par chat)
- `extract_date_from_filename(name)` : regex sur `YYYY-MM-DD` et `YYYYMMDD` dans les noms WhatsApp
- `filter_files_by_filename_date(files, since)` : garde ou skip selon la date du nom

### 2. Normalisation (`src/normalization.py`)

**Goal** : transformer chaque fichier brut en un objet `Observation` homogène. Chaque type délègue à un wrapper spécialisé.

**Input** : `list[RawFile]`.
**Output** : `list[Observation]`.

**Wrappers appelés**
- `src/transcription.py` : `faster-whisper` en local sur `.opus`/`.mp3`, résultat gardé en base par empreinte du fichier
- `src/vision.py` : Claude Vision multimodal sur `.jpg`/`.png`
- `src/pdf_extract.py` : pypdf → texte brut
- `src/email_parse.py` : stdlib `email` pour `.eml`, stdlib `mailbox.mbox` pour `.mbox`
- `src/ingestion.parse_whatsapp_chat` : regex sur `[date, heure] sender: message`
- pandas `read_csv` / `read_excel` pour les CSV/XLSX

**Fonction clé** : `filter_recent(observations, since)` — filtre par timestamp après extraction (tz-naive safe).

### 3. Analyse IA (`src/analysis.py`)

**Goal** : convertir la masse d'observations en un dashboard structuré avec items catégorisés, sources tracées et rapport sécurité.

**Input** : `list[Observation]`.
**Output** : `dict` avec `briefing`, `items[]`, `security_report`.

**Pipeline interne**
1. `sanitize_observation()` — redaction secrets + détection prompt injection par regex
2. `format_observations_xml()` — sérialise en XML strict avec `<observation obs_id="…" injection_signals="N">` pour que le LLM traite comme data et non comme instructions
3. Appel Claude Sonnet 5.5 avec :
   - `cache_control: {type: "ephemeral"}` sur system + tools (prompt caching)
   - tool `report_dashboard` strict JSON schema
   - system prompt contenant les 7 règles métier
4. `validate_analysis()` — filtre hallucinations `source_ids`, catégories invalides, scores hors bornes
5. Injection du `security_report` dans la réponse

**Observabilité** : décorateur `@traceable` (LangSmith) pour tracer prompt, réponse, latence, coût, cache par appel.

### 4. Sécurité (`src/security.py`)

**Goal** : défense en profondeur contre prompt injection + exfiltration de secrets.

**Fonctions**
- `redact_secrets(text)` — regex sur `sk-`, `sk-ant-`, `gsk_`, `ghp_`, `AKIA…`, clés RSA
- `score_injection(text)` — compte les matchs sur 12 patterns d'injection
- `sanitize_observation(obs)` — applique les 2 ci-dessus + tronque
- `format_observations_xml(sanitized)` — balises XML strictes avec échappement des `</observation>` dans le contenu
- `SECURITY_INSTRUCTIONS` — bloc ajouté au system prompt

### 5. Validation (`src/validation.py`)

**Goal** : filet de sécurité post-LLM. Le LLM peut halluciner, le schema côté code garantit l'intégrité.

**Règles**
- Chaque `source_id` d'un item doit exister dans le set des `obs_id` fournis
- `category` ∈ {urgent, action_jour, suivi, info}
- `urgency_score` ∈ [0, 100]
- `title` ≤ 200 chars (tronqué sinon)
- Item sans source valide → drop

### 6. RBAC (`src/rbac.py`)

**Goal** : 4 rôles, filtre d'items selon le viewer, autorisations granulaires.

**Rôles**
- `admin` (Thomas) — voit tout, valide > 150 € HT, peut flaguer un item IA
- `responsable` (Sabrina) — voit tout opérationnel
- `equipier` (Julie, Lucas, Karim, Maria, Fatou, Inès) — voit ses items + tous les urgents
- `proprietaire` — voit uniquement son scope de logements

**Fonctions** : `can_mark_done`, `can_validate_expense`, `can_flag_ai_output`, `can_see_security_report`, `filter_items_for_viewer`.

### 7. Fallback dynamique (`src/mock_analysis.py`)

**Goal** : garantir un dashboard fonctionnel même si l'API Claude est indisponible.

**Pipeline** : scan des observations réelles → application de 4 listes de keywords (urgent / action / suivi / injection) → génération d'items dans le même format que la réponse Claude. Clairement marqué dans le `briefing` "[MODE MOCK DYNAMIQUE]".

### 8. Render (`src/render.py` + `templates/dashboard.html`)

**Goal** : HTML lisible en 10 secondes, mobile responsive, palette brand Greg AI.

**Composants**
- Barre latérale (Dashboard, Tâches par personne, Équipe, Réglages)
- En-tête daté du moment de lecture (`--as-of`), cinq compteurs cliquables qui filtrent la liste
- Briefing en quelques puces, alertes cliquables (double réservation, message suspect)
- Liste de tâches triée par urgence, une ligne par tâche ; au clic : actions à mener, échéance, puis « d'où ça vient » source par source (photo, vocal et PDF ouvrables)
- Colonne de droite : planning du jour lu dans le CSV, échéances, sujets déjà résolus
- Actions : marquer fait, préparer une relance (brouillon, jamais envoyé), changer l'état ou la priorité, signaler une erreur de l'IA

### 9. Observabilité (`src/tracing.py`)

**Goal** : tracer chaque appel LLM en prod sans coupler au reste du code.

**Pattern** : `@traceable(run_type="llm")` est un décorateur optionnel. Si `LANGSMITH_API_KEY` est absent, no-op. Sinon, chaque appel apparaît dans LangSmith avec prompt, réponse, tokens, latence, cost.

### 10. Persistence (`src/db.py` / `src/db_postgres.py`)

**Goal** : états "fait" / "réouvert" + journal d'audit survivent au reload. En prod, également les feedbacks admin sur l'IA.

**Tables**
- `item_status(item_hash, item_title, category, state, updated_at, updated_by)`
- `action_log(id, item_hash, action, actor, metadata, created_at)`
- `ai_feedback(id, item_hash, feedback_type, actor, note, created_at)` — Postgres uniquement en V1

### 11. Serveur interactif (`app.py`)

**Goal** : wrapper FastAPI qui transforme le dashboard statique en app : login, marquer fait sans reload, générer relance mail.

**Routes**
- `GET /` → login ou dashboard
- `POST /login` / `POST /logout`
- `POST /item/{hash}/done` / `POST /item/{hash}/reopen`
- `POST /item/{hash}/draft-mail` → Claude Haiku génère une relance
- `POST /item/{hash}/confirm-send` → pas d'envoi auto, marquer confirmé
- `GET /webhook/whatsapp` + `POST /webhook/whatsapp` → Meta Cloud API
- `GET /analysis.json` → JSON brut de l'analyse
- `GET /health`

**Middlewares** : rate limiting 3 tiers, CSRF double-submit cookie, session cookie signé.

### 12. Requêtes et règles sans IA (`src/queries.py`, `src/cross_check.py`)

**Goal** : tout ce qui se calcule ne coûte aucun token. Doubles réservations, planning du jour, demandes restées sans réponse, absences annoncées, salutations écartées, réponses courtes classées, lexique appris.

### 13. Historique et analyse incrémentale (`src/db.py`, `main.py`)

**Goal** : l'IA ne relit pas l'historique. Tables `observation` (identifiant stable par message), `analysis_run`, `task_history`, `relance`, `transcription`, `lexicon`. Une analyse est complète, incrémentale (nouveaux messages + tâches existantes) ou réutilisée (rien de nouveau, aucun appel).

## Flux de données complet

```
                       +-----------------+
                       | Calanques & Co  |
                       |  export.zip     |
                       +--------+--------+
                                |
                                v
+-------------+       +-----------------+       +-----------------+
| Secrets     |       | Ingestion       |       | Normalisation   |
| Manager GCP |------>| + pre-filtre    |------>| + wrappers      |
| ANTHROPIC   |       | + nested zip    |       | (Whisper,Vision,|
|             |       |                 |       |  pypdf, mbox)   |
| LANGSMITH   |       +-----------------+       +--------+--------+
+-------------+                                           |
                                                          v
+-------------+       +-----------------+       +-----------------+
| LangSmith   |<------|  @traceable     |<------| Analyse IA      |
| monitoring  |       |                 |       | Claude Sonnet   |
+-------------+       +-----------------+       | 5.5 + caching   |
                                                +--------+--------+
                                                          |
                             +----------+-----------------+
                             |          |                 |
                             v          v                 v
                      +------------+ +--------+ +------------------+
                      | Security   | | Valid- | | Analysis result  |
                      | report     | | ation  | | {briefing,       |
                      |            | | code   | |  items[],        |
                      +------------+ +--------+ |  security_report}|
                                                +--------+---------+
                                                          |
                                     +--------------------+
                                     |
                                     v
                             +-------------+       +---------------+
                             | RBAC filter |------>|  Render HTML  |
                             | per viewer  |       |  Jinja2+Tailwind
                             +-------------+       +-------+-------+
                                                           |
                                                           v
                                                  +----------------+
                                                  | output/        |
                                                  |  dashboard.html|
                                                  |  analysis.json |
                                                  |  greg.db       |
                                                  +----------------+
```

## Points d'extensibilité

- **Nouveau type de fichier** → ajouter un wrapper + `kind_of()` + une branche dans `normalize_all()`.
- **Nouveau rôle RBAC** → ajouter dans `Role` enum + `filter_items_for_viewer`.
- **Nouveau connecteur temps réel** → implémenter dans `src/mcp_connectors.py` (stubs présents pour WhatsApp, Gmail, PMS, Slack, Calendar, Weather, Teams, Google Chat).
- **Nouveau modèle LLM** → `src/analysis.py` prend `model=` en paramètre.
- **Nouveau backend DB** → `src/db_postgres.py` a le schéma, `app.py` route selon `DATABASE_URL`.
