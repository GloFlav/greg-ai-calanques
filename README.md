# Greg AI — le Point du matin de Sabrina (Calanques & Co)

La page que Sabrina ouvre le jeudi 10 décembre 2026 à 8 h : ce qu'elle doit savoir et faire, du plus urgent au moins urgent, avec pour chaque point d'où vient l'information.

## Lancer

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # ffmpeg doit être installé pour les vocaux
cp .env.example .env                     # renseigner ANTHROPIC_API_KEY

python main.py chemin/vers/export-calanques-co.zip --since 2026-12-08 --as-of 2026-12-10T08:00
python app.py                            # http://localhost:8765
```

Relancée, l'analyse ne traite que ce qui est nouveau. `--full` force une analyse complète, `--skip-ai` produit une version par mots-clés signalée comme telle. Tests : `pytest` (50 tests).

## Ce que fait la page

- **À vous de faire** : en tête, les actions de Sabrina elle-même, triées par urgence, cochables. Une action cochée reste visible, barrée, et peut être décochée.
- **Tâches** : une ligne par tâche, classée par priorité, avec responsable, échéance et sous-tâches. « D'où ça vient » ouvre les sources (message, mail, planning, photo, PDF, vocal) avec auteur et horodatage.
- **Alertes calculées** : double réservation, codes d'accès écrits en clair, numéro inconnu qui demande les codes.
- **Relancer** : un bouton par demande restée sans réponse ; le message est préparé, jamais envoyé.
- **Sous-tâches synchronisées** : la même case se coche depuis « À vous de faire », la tâche ou sa carte Kanban, et toutes les vues suivent en 0,3 s. L'état suit les cases : une cochée, la tâche passe « en cours » ; toutes, « fini, en revue ».
- **Suivi** (Kanban avec les sous-tâches sur chaque carte ; ce que l'équipe a déclaré fait arrive dans « Fini, en revue »), **Équipe** (fiche par personne) et **Historique** (analyses, actions, relances).
- Filtres par responsable, recherche et période (tout, 48 h, intervalle).

## Organisation du code

```
main.py            analyse : export -> observations -> IA + règles -> base et page
app.py             serveur : page, API JSON, actions de Sabrina
src/sources/       lecture de l'export (WhatsApp, mails, PDF, photos, vocaux)
src/ai/            analyse Claude, sécurité, validation, coûts, traçage
src/rules/         ce qui se calcule sans IA (requêtes SQL, règles métier)
src/store/         SQLite : observations, analyses, états, historique
src/web/           rendu de la page, session, CSRF, limites de débit
templates/ static/ gabarit HTML, script et feuille de style compilée
tests/             50 tests
```

Les dépendances vont dans un seul sens : `store` ne dépend de rien, `sources` et `rules` s'appuient sur `store`, `ai` sur `sources`, et `web` assemble le tout.

## Choix

| Choix | Raison |
|---|---|
| Le code lit, l'IA raisonne | WhatsApp, `.mbox` avec PDF joints, CSV, photos et vocaux sont lus par le code. Claude Sonnet 5.5 croise et priorise via un outil à schéma JSON ; il ne produit pas de HTML. |
| Ce qui se calcule ne passe pas par l'IA | Requêtes et règles : double réservation, planning du jour, échéances, demandes sans réponse, absences, codes écrits en clair, réponses courtes. |
| Tout est historisé | Chaque message a un identifiant stable en base. Une nouvelle analyse n'envoie à l'IA que les messages nouveaux et les tâches existantes. Sans nouveauté, aucun appel. |
| Vocaux transcrits en local | `faster-whisper`, sans service externe ; une transcription n'est jamais refaite. |
| Toute tâche cite ses sources | Une tâche qui cite une source inexistante est rejetée par le code. |
| 48 h en priorité | Les 30 jours précédents restent en contexte : c'est ce qui fait remonter le mail du syndic du 07/12. |
| Les messages sont des données | Balises strictes, détection d'injection, secrets et codes d'accès masqués. Le message qui demande les codes à « l'Assistant IA » est signalé, pas exécuté. |
| FastAPI, gabarit HTML, SQLite | Le plus court chemin vers une page rapide : 52 Ko transférés, affichée en 0,13 s. `GET /api/dashboard` expose les mêmes données en JSON. |

| Analyse | Tokens en entrée | Coût | Durée |
|---|---|---|---|
| Complète (48 h + 30 jours de contexte) | 92 400 | 0,36 $ | 34 s |
| Incrémentale (5 vocaux nouveaux) | 11 700 | 0,11 $ | 28 s |
| Rien de nouveau | 0 | 0 | moins d'une seconde |

## Ce qui n'est pas fait

- La page est plus riche que « simple » : quatre onglets. L'accueil seul répond à la consigne.
- Transcription approximative (« cline » pour « clim ») ; la page le signale.
- Les réponses courtes (« fait », « je m'en occupe ») sont classées mais ne changent pas seules l'état d'une tâche.
- « Sans réponse » est une règle simple ; l'incrémental n'a été vérifié que sur un cas.
- Deux appels IA ont rendu une réponse inexploitable pendant le test : nouvelle tentative, puis arrêt sans rien écraser.
- Pas de jeu d'évaluation ; affichage mobile non vérifié ; connexion minimale.

## Avec plus de temps

1. Brancher les réponses courtes sur l'état des tâches, avec validation de Sabrina.
2. Jeu d'évaluation à partir de ses corrections, déjà enregistrées.
3. Arrivée des messages en continu plutôt que relecture d'un export.
4. Rôles par personne, interface React, Postgres, déploiement Cloud Run.
