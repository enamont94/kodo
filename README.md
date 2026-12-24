# KODO · You ask. It codes.

Agent de développement pour vos dépôts GitHub, utilisable depuis un téléphone ou un ordinateur. Vous décrivez une modification, Kodo lit le dépôt, écrit le code, montre le diff et ouvre une pull request après votre accord.

**État : pré-version.** Le détail de ce qui est prouvé et de ce qui ne l’est pas se trouve dans [docs/verification.md](docs/verification.md).

![Démo locale : conversation et graphe des opérations](docs/studio.png)

<img src="docs/mobile.png" width="260" alt="Relecture sur mobile, données de test">

## Ce que fait Kodo

1. Il télécharge le commit de base du dépôt et donne à Gemini des outils pour lister, chercher, lire, modifier, créer et supprimer des fichiers. Le modèle ne reçoit que ce qu’il demande à lire.
2. Quand un worker Docker est disponible, il installe les dépendances et lance de vraies commandes et de vrais tests dans un conteneur jetable, sans réseau après l’installation. En cas d’échec, il corrige trois fois au maximum.
3. Il s’arrête sur un diff à relire. Rien n’est publié sans votre validation.
4. Il crée une branche `kodo/<mission>`, un commit et une pull request par l’API GitHub. Jamais de force-push.
5. Il peut fusionner si le projet l’autorise, suivre la CI et préparer un retour arrière sous forme de nouvelle mission.

L’état de chaque mission est enregistré après chaque étape. Fermer l’application n’interrompt pas le travail ; un worker arrêté est remplacé et reprend au dernier point enregistré.

## Deux modes d’exécution

| | Dans l’API Vercel | Worker Docker ou GitHub Actions |
|---|---|---|
| Lire, modifier, publier | Oui | Oui |
| Continuer application fermée | Oui, par tranches de 280 s enchaînées | Oui |
| Commandes et tests | **Non**, affichés « non exécutés » | Oui |

## Démo locale

Python 3.12, Git et Node 24. La démo n’appelle ni Gemini ni GitHub : elle applique uniquement la consigne « Remplace X par Y » à un dépôt Git local.

```sh
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-demo.txt
npm ci --prefix web
sh demo.sh
```

Ouvrir http://localhost:3000. Ne jamais exposer ce mode sur un réseau.

## Tests

```sh
pip install -r requirements.txt pytest ruff
ruff check server tests
TEST_DATABASE_URL=postgresql://… TEST_REDIS_URL=redis://… python -m pytest -q
npm run build --prefix web
cd web && npx playwright install && npm run test:ui
```

Utiliser une base et un Redis jetables. Sans ces deux variables, les tests d’intégration sont ignorés ; sans Docker, ceux du conteneur aussi.

## Documentation

- [Architecture](docs/architecture.md)
- [Configuration et variables](docs/configuration.md)
- [Déploiement et worker](docs/deployment.md)
- [Sécurité](docs/security.md)
- [Preuves et limites](docs/verification.md)
- [Journal des versions](CHANGELOG.md)
