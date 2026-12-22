# Einstein IA

Einstein IA est une application web qui propose une conversation avec Gemini et la création de pages HTML avec aperçu isolé, affichage du code et téléchargement.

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

1. Après avoir publié ce dépôt sur GitHub, ouvrez [le déploiement Render](https://render.com/deploy?repo=https://github.com/andrianarimananalain-coder/Einstein-ia) et connectez-vous à Render.
2. Saisissez votre clé Gemini dans le champ `GEMINI_API_KEY` pendant la création du service. Gardez cette clé dans Render : ne l'ajoutez jamais au dépôt ni à un message.
3. Lancez le déploiement. Render installe les dépendances et démarre automatiquement l'application à partir de `render.yaml`.

Le forfait gratuit Render peut mettre le service en veille après une période d'inactivité ; le premier chargement suivant peut prendre un moment.
