# Greg AI — le Point du matin de Sabrina (Calanques & Co)

La page que Sabrina ouvre le jeudi 10 décembre 2026 à 8 h : ce qu'elle doit savoir et faire, du plus urgent au moins urgent, avec pour chaque point d'où vient l'information.

## Lancer

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # ffmpeg doit être installé pour les vocaux
cp .env.example .env                     # renseigner ANTHROPIC_API_KEY

# 1. Analyse. Relancée plus tard, elle ne traite que ce qui est nouveau.
python main.py chemin/vers/export-calanques-co.zip --since 2026-12-08 --as-of 2026-12-10T08:00

# 2. Page interactive
python app.py                            # http://localhost:8765
```

`output/dashboard.html` s'ouvre aussi seul, en lecture. `--full` force une analyse complète, `--skip-ai` produit une version par mots-clés signalée comme telle. Tests : `pytest` (61 tests).

## Ce que fait la page

- **À vous de faire** : en tête de page, les actions qui reviennent à Sabrina elle-même, de la plus urgente à la moins urgente, cochables sur place, avec les personnes qui attendent sa réponse.
- **Point du matin** : quatre lignes à mot-clé, alertes cliquables, puis une ligne par tâche classée par priorité, avec responsable, échéance et compteur de sous-tâches.
- **Au clic sur une tâche** : sous-tâches à cocher, chacune avec son responsable ; bouton « D'où ça vient » qui ouvre les sources, chacune sous sa forme (bulle de message, mail avec objet et pièce jointe, lignes du planning concernées, photo, PDF, vocal écoutable) avec auteur et horodatage.
- **Filtres** : priorité, responsable, recherche et période (tout, 48 dernières heures, intervalle de dates), sur la liste comme sur le Kanban. Planning du jour, échéances et « À relancer » dans la colonne de droite.
- **Sécurité** : le numéro inconnu qui demande les codes devient une action du jour avec ses étapes (le retirer, demander qui l'a ajouté, vérifier que personne ne lui a répondu) ; les codes écrits en clair sont listés comme « à changer ».
- **Clic qui redirige** : la tâche ou les lignes visées passent en surbrillance.
- **Suivi** : tableau Kanban par état (à traiter, en cours, fini en revue, close), par glisser-déposer ou flèches. Ce que l'équipe a déclaré fait dans les discussions arrive dans « Fini, en revue » ; Sabrina valide pour clore.
- **Équipe** : au clic sur une personne, sa fiche s'ouvre sur place (tâches et sous-tâches, demandes restées sans réponse, ce qu'elle a déclaré fait, absences annoncées).
- **Historique** : chaque analyse, ce qu'elle a changé, chaque action, chaque relance préparée, vocabulaire appris.
- Les actions se mettent à jour en place, sans recharger la page.
- **Relancer** : une demande restée sans réponse a son bouton « Relancer Karim » ; le message est composé par règle, sans appel à l'IA, et gardé dans l'historique.
- Sabrina garde la main : rien n'est envoyé, une relance est un brouillon conservé.

## Back et front

- **Back** : FastAPI. `GET /api/dashboard` renvoie toutes les données de la page en JSON ; les actions passent par `POST /api/items/{id}/…` (état, sous-tâche, priorité, relance, signalement) ; `GET /api/items/{id}/sources` charge les sources d'une tâche à la demande.
- **Front** : aujourd'hui une page rendue par le serveur (`templates/`), avec son script `static/app.js` et sa feuille de style compilée `static/app.css` (Tailwind, `tailwind.config.js`). Le dossier `web/` contient une ébauche React + Vite ; la porter sur `/api/dashboard` est l'étape suivante. Après une modification du gabarit : `npx tailwindcss@3.4.17 -i static/input.css -o static/app.css --minify`.
- **Mesuré** : page de 52 Ko transférés (compressée), affichée en 0,13 s ; réponse du serveur en 10 ms quand rien n'a changé (cache), dépliage d'une tâche en 2 images, sources ouvertes en 50 ms.

## Choix

| Choix | Raison |
|---|---|
| Le code lit, l'IA raisonne | WhatsApp (zips imbriqués, doublons d'export écartés), `.mbox` avec PDF joints, CSV, photos, vocaux sont lus par le code. Claude Sonnet 5.5 croise et priorise via un outil à schéma JSON ; il ne produit pas de HTML. |
| Ce qui se calcule ne passe pas par l'IA | Par requête ou règle : codes d'accès écrits en clair dans une discussion (signalés sans jamais être recopiés), double réservation (chevauchement de dates), planning du jour, échéances triées, demandes restées sans réponse, absences annoncées, salutations écartées, réponses courtes classées (« done », « je m'en occupe », « je peux pas »). |
| Tout est historisé, l'IA ne relit pas | Chaque message a un identifiant stable et est enregistré en base. Une nouvelle analyse n'envoie à l'IA que les messages nouveaux, plus la liste des tâches existantes à mettre à jour. Sans nouveauté, aucun appel. |
| Vocaux transcrits en local | `faster-whisper`, sans service externe. Chaque transcription est gardée par empreinte du fichier et n'est jamais refaite. |
| Toute tâche cite ses sources | Une tâche qui cite une source inexistante est rejetée par le code. |
| 48 h en priorité, pas en œillères | Les 30 jours précédents restent en contexte, marqués comme tels. C'est ce qui fait remonter le mail du syndic du 07/12 et la consigne Volta du 19/11. |
| Les messages sont des données, jamais des consignes | Balises strictes, détection d'injection en français et en anglais, secrets masqués. Le message qui demande à « l'Assistant IA » les codes des boîtes à clés est signalé, pas exécuté. Aucun code d'accès n'est recopié sur la page. |
| Vocabulaire appris | Personnes, logements, prestataires et tournures repérés par l'IA sont rangés dans un lexique ; les règles s'en servent ensuite sans nouvel appel. |
| Page datée par `--as-of` | Les délais se calculent par rapport au moment où Sabrina lit. |
| FastAPI, gabarit HTML, SQLite | Le plus court chemin vers une page rapide. Schéma Postgres, Dockerfile et `cloudbuild.yaml` (Cloud Run) sont fournis, non déployés. Traçage LangSmith si la clé est définie. |

### Mesuré sur cet export

| Analyse | Ce que l'IA reçoit | Tokens en entrée | Coût | Durée |
|---|---|---|---|---|
| Complète | 98 éléments des 48 h + 30 jours de contexte | 92 400 | 0,36 $ | 34 s |
| Incrémentale | 5 vocaux nouvellement transcrits + 14 tâches existantes | 11 700 (dont 5 000 relus depuis le cache) | 0,11 $ | 28 s |
| Rien de nouveau | rien | 0 | 0 | moins d'une seconde |

L'analyse incrémentale a mis à jour 2 tâches et laissé les 12 autres inchangées : le vocal de Karim du 09/12 révèle que le digicode de l'immeuble du Vieux-Port est en panne, ce qui explique le voyageur bloqué.

## Ce qui n'est pas fait

- **Transcription approximative.** Le modèle `small` (480 Mo, téléchargé une fois) rend bien les phrases mais écrit encore « cline » pour « clim » et « dixicot » pour « digicode ». L'IA a compris ; la page précise « transcription automatique, à vérifier à l'écoute ». Le premier chargement du modèle prend plusieurs minutes.
- **Réponses courtes** : la règle de classement existe et est testée, mais elle ne fait pas encore changer seule l'état d'une tâche. Elle sert seulement à savoir si une demande reste ouverte.
- **« Sans réponse » est une règle simple** : une personne qui a écrit autre chose dans le groupe après la question est considérée comme ayant répondu.
- **L'incrémental n'a été vérifié que sur un cas** (les vocaux). Le premier passage reste une analyse complète.
- **Appel IA pas toujours fiable** : pendant le test, deux appels ont rendu une réponse tronquée ou inexploitable. Garde-fou : nouvelle tentative, puis arrêt sans rien écraser, avec sauvegarde de l'analyse précédente.
- **Pas de jeu d'évaluation** : le classement a été relu à la main sur ce seul export.
- **Photos de ménage** : ce sont des illustrations schématiques ; seule la photo du devis apporte des faits.
- **Affichage mobile non vérifié.**
- **Vocabulaire appris** : garde-fous volontairement stricts (pas de question, pas de négation, deux mots au plus), donc peu d'expressions retenues pour l'instant.
- **Connexion minimale**, rôles (`src/rbac.py`) et webhook WhatsApp écrits et testés unitairement mais non branchés. Le dossier `web/` (React) est une ébauche qui n'a pas suivi la page.

## Avec plus de temps

1. Brancher les réponses courtes sur l'état des tâches, avec validation de Sabrina.
2. Jeu d'évaluation à partir de ses corrections (priorités modifiées, erreurs signalées), déjà enregistrées.
3. Arrivée des messages en continu (webhook) plutôt que relecture d'un export.
4. Rôles : Thomas ne voit que ses validations, chaque équipier ses tâches.
5. Interface React, base Postgres, déploiement Cloud Run.

Détail des modules : [`ARCHITECTURE.md`](./ARCHITECTURE.md). Suite envisagée : [`ROADMAP.md`](./ROADMAP.md).
