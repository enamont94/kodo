# KODO · You ask. It codes.

Studio de développement pour les dépôts GitHub autorisés. Version pilote. [Déploiement multiservice et liaisons](docs/services.md) · [Graphe mobile](docs/mobile-graph.png) · [Graphe ordinateur](docs/graph.png). [Preuves des dix phases](docs/verification.md) · [Dépendances et licences](docs/audit.md) · [Mobile](docs/mobile.png)

![Studio Kodo en mode local](docs/studio.png)

## Lancer la démo

Sur Linux ou macOS avec Python 3.12, Git et Node 24, depuis la racine du dépôt, dans un environnement sans configuration de production.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements-demo.txt
npm ci --prefix web
sh demo.sh
```

Ouvrir http://localhost:3000 et choisir **Modifier le titre**, puis la flèche. Dans **Diff**, contrôler le remplacement de Bonjour par Bienvenue. Ouvrir **Aperçu**, puis **Annuler par revert**. La nouvelle branche contient un commit inverse. Les données persistent dans .kodo/demo.

La démo utilise SQLite, un dépôt Git local et la syntaxe déterministe « Remplace X par Y ». Elle ne lance aucun code provenant du dépôt. Les utilisateurs partagent une identité de test. Ne jamais exposer ce mode sur un réseau.

## Configurer le pilote

1. Installer les dépendances complètes avec `pip install -r requirements-worker.txt`. Préparer une machine Linux dédiée au worker avec Git et un moteur Docker isolé, idéalement rootless. Le worker conserve les dépôts. L’API et le worker partagent la base et la file. Les conteneurs de tests ne reçoivent ni socket ni répertoire Git.
2. Partir de [.env.example](.env.example). Exporter la configuration avant le démarrage via un gestionnaire de secrets. Les scripts ne lisent pas automatiquement ce fichier. Garder KODO_DEMO à 0. Fournir une base PostgreSQL Supabase dédiée avec TLS et un rôle privé autorisé à créer le schéma kodo. Ne pas exposer ce schéma via PostgREST. Créer les comptes Supabase Auth par invitation. L’API vérifie chaque jeton auprès de Supabase et contrôle le propriétaire des missions.
3. Démarrer Redis privé avec persistance AOF. Pour un essai local, utiliser `docker compose -f infra/compose.yaml up -d` et REDIS_URL=redis://127.0.0.1:6379/0. En production, utiliser TLS et des ACL. La file Redis réveille le worker, PostgreSQL conserve les états et permet de récupérer un réveil perdu.
4. Créer une GitHub App privée, installée uniquement sur le dépôt de test. Accorder Contents et Pull requests en lecture/écriture, Metadata en lecture et éventuellement Deployments en lecture. Interdire le contournement des protections, exiger les vérifications CI et les revues, activer squash merge. Monter la clé PEM chiffrée et sa phrase secrète séparément. Associer dans PROJECTS l’identifiant d’installation, les UUID Supabase autorisés et les branches. Retirer immédiatement les accès révoqués. La connexion est administrée côté serveur.
5. Pour un dépôt Python simple, construire une image sans contexte de code par `docker build -t kodo-python:local - < infra/Dockerfile.python`. Adapter l’image aux dépendances du projet et la figer par digest. Les quatre commandes de contrôle viennent exclusivement de PROJECTS. Chacune démarre dans un conteneur neuf hors réseau. Les dépendances doivent être disponibles dans l’image. Conserver des tests d’acceptation externes immuables dans l’image pour les changements à haut risque.
6. Installer localement un modèle Ollama compatible chat et JSON. Déclarer son identifiant dans MODELS. EMBED_MODEL active le classement sémantique local sur 32 fichiers présélectionnés. Définir les plafonds rpm, context_bytes, max_calls et seconds. Trois tentatives de correction au maximum. Le quota est de 30 créations par utilisateur et par heure. Le bouton Arrêter est coopératif entre les appels et pendant les contrôles.
7. Pour démarrer les services, lancer séparément les commandes suivantes à la racine. Terminer TLS devant FastAPI, désactiver la mise en tampon SSE et définir WEB_ORIGIN exactement. Sur Vercel, conserver la racine du dépôt et suivre [la configuration multiservice](docs/services.md). Ne jamais utiliser un préfixe public pour une clé serveur.

```sh
python -m uvicorn server.api:app --host 127.0.0.1 --port 8000
python -m server.worker
npm run build --prefix web
KODO_LOCAL_API=http://127.0.0.1:8000 npm run start --prefix web
```

## Fournisseurs et confidentialité

Les projets sont locaux par défaut. Le worker emploie le SDK OpenHands pour les appels, puis applique des changements structurés à ancres uniques. Les rôles Architect et Designer produisent des conseils selon la mission. Developer propose les modifications. QA peut vérifier les critères après les contrôles. Exploration, contrôle de sécurité et publication sont des étapes déterministes.

- Lancer `python -m server.gateway` pour relever les domaines du catalogue, interroger les identifiants disponibles et tester les alias configurés sur une tâche synthétique. Le rapport se trouve dans KODO_HOME/registry.json. La découverte ne donne aucun droit de transmettre du code.
- Pour la passerelle, installer séparément le proxy LiteLLM communautaire et lancer `litellm --config infra/litellm.yaml` avec OLLAMA_BASE et LITELLM_MASTER_KEY. Utiliser une URL LITELLM_URL terminée par /v1. Déclarer les alias dans MODELS avec leur id et leur indicateur free vérifié. Affecter seulement les alias autorisés à models et fallback dans PROJECTS.
- Pour un projet explicitement non confidentiel, local=false autorise les modèles distants sélectionnés. public_files doit associer chaque chemin public à l’empreinte SHA-256 exacte de son contenu UTF-8 normalisé. Les fichiers modifiés cessent d’être transmissibles dès que leur empreinte change. Les pièces jointes et les journaux détaillés restent locaux. Le texte de la demande est communiqué au fournisseur choisi. Ne jamais y placer de secret. Le filtrage par motifs ne détecte pas toutes les formes de secrets.
- Les modèles payants exigent simultanément FREE_ONLY=false et une autorisation nominative dans paid et models. Aucune découverte ne garantit un tarif. Prévoir des plafonds côté fournisseur et proscrire les routes payantes internes au proxy gratuit.

## Publication et reprise

La revue humaine est requise pour chaque publication distante. Le worker vérifie l’arbre Git approuvé, effectue un commit, pousse uniquement kodo/ID et crée la PR. Aucun force push. L’option merge autorise une demande manuelle. L’option supplémentaire auto_merge affiche un choix distinct à confirmer pour la mission. Une tentative unique exige une branche protégée, une base inchangée, le SHA attendu et un état GitHub clean. Si les contrôles sont encore en attente, la PR reste ouverte. Le bouton de vérification lit le dernier statut GitHub Deployments du SHA, si disponible.

Après une fusion effectuée par Kodo, le rollback crée une nouvelle demande de revert à contrôler. En cas d’interruption pendant la publication, vérifier la branche et la PR distantes avant toute relance. Les espaces de travail et les événements sont conservés. Configurer une politique de rétention, des sauvegardes chiffrées et une supervision du worker avant d’ouvrir le service à des utilisateurs tiers.
