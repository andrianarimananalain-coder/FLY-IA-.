# Oryndelle AI 
Oryndelle AI 
est une application web qui propose une conversation avec Gemini et la création de pages HTML avec aperçu isolé, affichage du code et téléchargement.

L'interface utilise un thème clair responsive. Le menu « Langue » sélectionne la langue des réponses et des pages générées (français, anglais, espagnol ou allemand) ; le choix est conservé dans le navigateur.

Le compte Oryndelle AI est facultatif et utilise une adresse e-mail et un mot de passe (12 caractères minimum). Les mots de passe sont hachés et les sessions utilisent un cookie HTTP-only. L'inscription ne vérifie pas l'adresse e-mail et aucun parcours de récupération du mot de passe n'est configuré. Pour conserver les comptes entre redéploiements, configurez `ACCOUNT_DB` sur un volume persistant ; le système de fichiers du forfait Render gratuit est éphémère.

Le bouton « + » du champ de message permet d'ajouter jusqu'à 8 images, PDF ou fichiers texte/code, ou de sélectionner un dossier. Les fichiers sont envoyés à Gemini pour analyse, avec une limite de 6 Mo par fichier et 12 Mo au total ; ils ne sont pas enregistrés par l'application.

## Base de connaissances locale

FLY IA indexe automatiquement les fichiers `.txt`, `.md` et `.html` placés dans le dossier `knowledge/`.
Chaque fichier est découpé en passages, indexé dans une base SQLite locale avec recherche plein texte et utilisé pour enrichir les requêtes envoyées à Gemini.

La conversation peut fonctionner sans clé Gemini grâce à la recherche dans cette base. Ajoutez vos documents avant le démarrage :

```text
knowledge/
  documentation.md
  procédures.txt
  reference.html
```

Pour indexer un document directement depuis une application cliente :

```bash
curl -X POST http://127.0.0.1:8000/api/knowledge/documents \
  -H "Content-Type: application/json" \
  -d '{"title":"Guide","source":"api/guide.md","content":"Contenu documentaire..."}'
```

Les points d'entrée disponibles sont :

- `GET /api/knowledge/status` : nombre de documents, passages et moteur actif.
- `POST /api/knowledge/documents` : ajouter ou remplacer un document.
- `POST /api/knowledge/reindex` : réindexer le dossier `knowledge/`.

## Installation

1. Installez Python 3.10 ou plus récent.
2. Créez un environnement virtuel et installez les dépendances :

   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows : .venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. Copiez `.env.example` vers `.env`, puis remplacez `GEMINI_API_KEY` par votre clé API Gemini. La clé reste côté serveur et n'est jamais envoyée au navigateur.
4. Démarrez l'application :

   ```bash
   uvicorn main:app --reload
   ```

5. Ouvrez <http://127.0.0.1:8000>.

`GEMINI_MODEL` peut être défini dans `.env` pour choisir un autre modèle Gemini. Les conversations sont conservées uniquement en mémoire dans l'onglet du navigateur et sont effacées avec « Nouvelle conversation ».

Les pages générées sont affichées dans une iframe isolée et ne sont pas exécutées par le serveur.

## Déploiement sur Render

1. Après avoir publié ce dépôt sur GitHub, ouvrez [le déploiement Render](https://render.com/deploy?repo=https://github.com/andrianarimananalain-coder/FLY-IA) et connectez-vous à Render.
2. Saisissez votre clé Gemini dans le champ `GEMINI_API_KEY` pendant la création du service. Gardez cette clé dans Render : ne l'ajoutez jamais au dépôt ni à un message.
3. Lancez le déploiement. Render installe les dépendances et démarre automatiquement l'application à partir de `render.yaml`.

Le forfait gratuit Render peut mettre le service en veille après une période d'inactivité ; le premier chargement suivant peut prendre un moment.
