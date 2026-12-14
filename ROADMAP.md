# Roadmap

## V1 — Livré

### Pipeline
- Ingestion multi-format : `.opus`, `.mp3`, `.jpg`, `.pdf`, `.eml`, `.mbox`, `.txt`, `.csv`, `.xlsx`, `.zip` récursif
- Pré-filtre 48h sur la date dans le nom de fichier (gain 6× sur Vision)
- Normalisation vers un modèle `Observation` unique
- Analyse Claude Sonnet 5.5 avec function calling + prompt caching
- Validation côté code (filtre hallucinations)
- Fallback mock dynamique si API indisponible

### Sécurité
- Détection prompt injection (12 regex)
- Redaction de secrets (7 regex : clés API, tokens, clés RSA)
- Format XML strict pour les observations
- Rapport sécurité visible dans le dashboard

### RBAC
- 4 rôles (admin / responsable / équipier / propriétaire)
- Scope par logement pour les propriétaires
- Filtre d'items au render

### Infra
- Dockerfile multi-stage, non-root user
- `cloudbuild.yaml` pour GCP Cloud Run
- `.env.example` complet
- Postgres schema prêt pour Cloud SQL
- LangSmith tracing (opt-in via env var)

### UI
- Dashboard HTML Jinja2 + Tailwind
- Palette brand Greg AI (`getgreg.ai`)
- Marquer fait / rouvrir / générer relance

### Qualité
- 44 tests pytest
- Logging JSON structuré
- CSRF double-submit cookie
- Rate limiting 3 tiers (default / write / webhook)

---

## V2 — Prochaines étapes (< 2 semaines)

### Ingestion temps réel
- [ ] Webhook WhatsApp Meta Cloud API en production (stubs présents)
- [ ] Webhook Gmail / Microsoft Graph pour les mails
- [ ] Trigger Cloud Run pour ingestion incrémentale (vs batch quotidien)
- [ ] Cache Claude Vision + Groq Whisper par `hash(fichier)` pour éviter re-traitement

### Qualité IA
- [ ] Batch Claude Vision (plusieurs images dans un seul message) — réduit les appels sur les galleries
- [ ] Déduplication sémantique des observations (plusieurs messages WhatsApp sur le même sujet → un seul item)
- [ ] Monitoring budget tokens par appel avec alerte seuil
- [ ] OCR pour PDFs scannés (pytesseract ou Claude Vision page par page)
- [ ] Mini eval set (20-30 items connus) pour mesurer les régressions prompt

### Feedback humain
- [ ] UI admin pour flaguer un item comme hallucination / mauvaise catégorie (table `ai_feedback` déjà schema-ready)
- [ ] Export de l'eval set depuis `ai_feedback` pour prompt tuning
- [ ] Hillclimbing manuel : A/B sur le system prompt avec 2-3 variantes

### RBAC avancé
- [ ] 2FA pour comptes admin / responsable
- [ ] Journal d'audit exportable (qui a vu quoi, quand)
- [ ] Permission granulaire par logement (propriétaire multi-biens)

### UI
- [ ] Capture d'écran + export PDF du dashboard pour affichage papier
- [ ] Mode live : re-polling toutes les 30 min avec diff visuel
- [ ] Vue mobile dédiée (déjà responsive, à peaufiner)
- [ ] Réponses suggérées (Claude Haiku) pré-remplies non envoyées

---

## V3 — Vision long terme

### Multi-agent architecture
- [ ] Agent spécialisé par domaine (maintenance / voyageurs / finances / linge) pour des analyses plus fines
- [ ] Agent escalation : détecte les sujets qui n'ont pas progressé après N jours et escalade à Thomas
- [ ] Agent proactif : propose des actions à Sabrina avant qu'elle ne les demande (ex: devis peinture après l'avis 2 étoiles)

### Intégrations
- [ ] Agendas personnels (Google Calendar / iCal) de chaque équipier pour ne pas assigner à quelqu'un off
- [ ] Channel manager PMS (Smoobu / Hostaway / Lodgify) pour les réservations en temps réel
- [ ] Fournisseurs récurrents (Volta / blanchisserie Nadia / serrurier Stéphane) — contacts et devis centralisés

### Données enrichies
- [ ] Météo J+3 pour anticiper (vent → fermer les volets, pluie → check les gouttières)
- [ ] Prix moyens marché pour benchmark (avis clients vs occupation vs tarif)
- [ ] Historique voyageur : détection clients difficiles / fidèles

### Infra scale
- [ ] Message queue (Cloud Tasks / Pub/Sub) pour les ingestions async
- [ ] Workflow orchestrator (Cloud Workflows ou Airflow) pour les pipelines nocturnes
- [ ] Multi-tenant : une instance pour N conciergeries
- [ ] API publique pour l'interface React (séparation front/back complète)

### Compliance
- [ ] Chiffrement au repos des exports (codes de boîtes à clés, PII voyageurs)
- [ ] Rotation automatique des API keys
- [ ] RGPD : droit à l'oubli sur les observations individuelles
- [ ] Audit externe du pipeline IA
