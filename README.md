# Greg AI — le briefing de Sabrina (Calanques & Co)

La page que Sabrina ouvre le jeudi 10 décembre 2026 à 8 h : ce qu'elle doit savoir et faire, du plus urgent au moins urgent, avec pour chaque point d'où vient l'information.

## Lancer

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # renseigner ANTHROPIC_API_KEY (GROQ_API_KEY pour les vocaux)

# 1. Analyse : dézippe, lit tout, appelle l'IA, écrit output/analysis.json et output/dashboard.html
python main.py chemin/vers/export-calanques-co.zip --since 2026-12-08 --as-of 2026-12-10T08:00

# 2. Page interactive
python app.py                 # http://localhost:8765
```

`output/dashboard.html` s'ouvre aussi directement, en lecture seule. Sans clé API, `--skip-ai` produit une version dégradée par mots-clés, signalée comme telle. Tests : `pytest` (52 tests).

## Ce que fait la page

- Une ligne par tâche, classée par priorité, avec responsable, échéance et compteur de sous-tâches (`1/3`). Les groupes « À suivre » et « Infos » sont repliés.
- Au clic : les sous-tâches à cocher, chacune avec son responsable, puis « d'où ça vient » : chaque source (WhatsApp, mail, planning, photo, PDF) avec auteur, horodatage et extrait. Photos, vocaux et PDF s'ouvrent depuis la page.
- Résumé du matin en quatre lignes à mot-clé, alertes cliquables (double réservation, message suspect), filtres par priorité, responsable et « 48 h seulement », planning du jour et échéances lus dans les données.
- Sabrina garde la main : clore une tâche, changer son état ou sa priorité, signaler une erreur de l'IA, préparer une relance qui n'est jamais envoyée. Chaque action est journalisée.

## Choix

| Choix | Raison |
|---|---|
| Lecture déterministe, puis un seul appel IA structuré | Le code lit WhatsApp (zips imbriqués), `.mbox` et pièces jointes PDF, CSV, PDF. Claude Sonnet 5.5 croise et priorise via un outil à schéma JSON. Pas de HTML généré par l'IA. |
| Toute tâche cite ses sources | Les identifiants de source sont vérifiés par le code : une tâche qui cite une source inexistante est rejetée. |
| 48 h en priorité, pas en œillères | Les médias sont limités aux 48 h (coût). Les messages et mails des 30 jours précédents restent visibles de l'IA, marqués « contexte ». C'est ce qui fait remonter le mail du syndic du 07/12 ou la consigne Volta du 19/11. |
| Contrôles sans IA quand c'est calculable | La double réservation du Studio Joliette (R2734 / R2735) est trouvée par comparaison de dates dans le planning. |
| Aucun code d'accès sur la page | L'IA a l'interdiction de recopier un code, et le programme masque tout code cité après le mot « code ». Un premier essai avait recopié le code du local dans un titre. |
| Les messages sont des données, jamais des consignes | Balises strictes, détection de motifs d'injection en français et en anglais, masquage des secrets. Le message du 09/12 à 10 h 30 qui demande à « l'Assistant IA » les codes des boîtes à clés est signalé, pas exécuté. |
| Page datée par `--as-of` | Les délais (« devis valable jusqu'à 12 h ») se calculent par rapport au moment où Sabrina lit, pas à l'heure du lancement. |
| Résultat mis en cache | La page relit `analysis.json` ; l'IA n'est pas rappelée à chaque affichage. |
| FastAPI + gabarit HTML, SQLite | Le plus court chemin vers une page rapide. Le schéma Postgres, le Dockerfile et `cloudbuild.yaml` (Cloud Run) sont fournis mais non déployés. Traçage LangSmith actif si `LANGSMITH_API_KEY` est défini. |

Une analyse complète prend environ 30 secondes et coûte environ 0,35 $ (85 000 tokens en entrée, contexte compris). Si aucun message n'est nouveau depuis la dernière analyse, l'IA n'est pas rappelée ; les photos déjà décrites sont lues dans un cache.

## Ce qui n'est pas fait

- **Pas de lecture incrémentale.** Le programme sait quels messages il a déjà vus et saute l'appel IA si rien n'a changé, mais dès qu'un message arrive il relit tout l'export.
- **Appel IA pas toujours fiable.** Sur les relances d'aujourd'hui, deux ont rendu une réponse tronquée ou inexploitable. D'où le garde-fou : nouvelle tentative, puis arrêt sans rien écraser, avec sauvegarde `analysis.json.bak`.
- **Vocaux non transcrits.** Ma clé Groq est refusée (erreur 401). Le vocal de Karim du 09/12 à 9 h 02 apparaît donc comme « à écouter », sans contenu inventé. Le code de transcription est en place, non vérifié sur ce jeu.
- **Photos de ménage peu utiles.** Ce sont des illustrations schématiques ; seule la photo du devis Clim Express apporte des faits (180 € HT, 570 € HT max, validité 10/12 à 12 h).
- **Pas de jeu d'évaluation.** La qualité du classement a été relue à la main sur ce seul export.
- **Le dossier `web/` (React + Vite) est une ébauche** qui lit `/api/analysis` ; elle n'a pas suivi les dernières évolutions de la page et n'est pas le livrable.
- **Connexion minimale** (mot de passe unique optionnel). Les rôles de `src/rbac.py` et le webhook WhatsApp sont écrits et testés unitairement, pas branchés sur la page.
- **Les scores d'urgence sont un jugement du modèle** guidé par une grille dans le prompt, pas un calcul.

## Avec plus de temps

1. Faire transcrire les vocaux et relancer l'analyse.
2. Constituer un jeu d'évaluation à partir des corrections de Sabrina (changements de priorité et signalements sont déjà enregistrés).
3. Analyse incrémentale à l'arrivée de chaque message plutôt qu'un lot complet, avec mise en cache des descriptions d'images.
4. Brancher les rôles : Thomas ne voit que ses validations, chaque équipier ses tâches.
5. Passer l'interface en React et la base en Postgres, déployer sur Cloud Run.

Détail des modules : [`ARCHITECTURE.md`](./ARCHITECTURE.md). Suite envisagée : [`ROADMAP.md`](./ROADMAP.md).
