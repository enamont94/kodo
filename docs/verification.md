# Vérifications · 14 décembre 2026

## Version mobile et multiservice

- Vercel CLI 69.1.0, vercel dev --local sur 127.0.0.1, FastAPI et Next.js sur deux ports attribués par la CLI. Aucun réglage manuel de la liaison. Réponses HTTP 200 pour /, /api/health, /api/studio, POST /api/jobs et SSE. Les routes /studio, /api/docs, /api/openapi.json et /api/unknown renvoient 404.
- Deux tests Playwright réussis en 14,2 secondes avec ce routage. Chromium en 390 × 844 a soumis une modification, rechargé la page et vérifié le graphe et le diff de la branche locale. Commit éphémère bedc6a2079793e16f29db3479103ed177ace6bc0. Le test ordinateur couvre également Monaco, xterm, l’aperçu et le revert.
- 33 tests Python réussis avec PostgreSQL et Redis de test, deux avertissements de dépréciation. Les nouveaux tests couvrent la pause après édition, la reprise, l’accès aux fichiers après retrait de l’espace local, les permissions et la découverte OpenAPI avec réponses contrôlées.
- Export Next.js pour Capacitor vérifié avec une origine HTTPS fictive. Aucune signature mobile. Les captures viennent du navigateur de test et le mode démo ne contacte pas GitHub. Les alertes, le micro, les fournisseurs externes et la chaîne GitHub App vers Docker restent à qualifier.

## Historique du premier pilote

Les tests ont été exécutés sur Linux, Python 3.12 et Node 24. Le lancement local par demo.sh a répondu HTTP 200 sur / et /studio. Les captures [ordinateur](studio.png) et [mobile](mobile.png) viennent de Chromium.

| Phase | Preuve reproductible | Limite |
|---|---|---|
| 1. Infrastructure | test_services sur PostgreSQL 16 et Redis 6.2 réels. test_auth refuse un jeton absent. | Compte Supabase distant non testé. |
| 2. GitHub | test_encrypted_app_key vérifie le JWT et les permissions du jeton demandé. test_access contrôle les droits. | Endpoint d’installation simulé. |
| 3. Gateway | test_policy, test_fallback pour 429 et 503. Le SDK OpenHands envoie deux requêtes HTTP à un serveur de test. | Aucune inférence réelle ni validation des tarifs. |
| 4. Agent | test_services applique un premier changement, reçoit Expected Beta, corrige et atteint review. | Réponses du modèle déterministes, contrôle QA substitué. |
| 5. Exécution | test_docker vérifie les arguments. Playwright lit le journal SSE. | Aucun moteur Docker disponible, isolation réelle à valider. |
| 6. Correction | test_fail conserve le dépôt sans pousser. test_services vérifie la deuxième requête et l’exclusion du fichier .env. | Suite d’un dépôt distant non exécutée. |
| 7. Publication | test_publish_pr pousse dans Git local, vérifie les requêtes de PR et de fusion simulées. test_publish_tampering refuse un arbre différent. | Pas de publication par une GitHub App installée. |
| 8. Interface | Build Next.js réussi. Deux tests Playwright réussis dont la navigation mobile à 390 px. | Aucun déploiement Vercel. |
| 9. Sécurité | test_paths, test_symlink, test_stop, test_merge_protections et test_flow. | Pas d’audit indépendant ni de test d’évasion. |
| 10. Démonstration | Chromium vérifie mission, branche, diff, fichier, aperçu, revert. Git compare le résultat à main. | Le dépôt éphémère ne figure pas sur GitHub. |

## Reproduire les contrôles

Dans un environnement virtuel avec les dépendances complètes, définir TEST_DATABASE_URL et TEST_REDIS_URL vers une base jetable et une file vide dédiées au test. Sans TEST_DATABASE_URL, le test d’intégration est ignoré. Pour Playwright, démarrer la démo sur localhost dans un terminal séparé, ou lancer Next en production avec l’API et le worker en mode démo.

```sh
pip install pytest ruff
ruff check server tests
python -m pytest -q -s
cd web
npm ci
npm run build
npx playwright install chromium
npm test
```

Résultat du dernier passage serveur, 27 tests réussis, deux avertissements de dépréciation AnyIO et LiteLLM. Le test Git a produit localement 6d65dd74106e71e1de6cc6fcb61a30474e4e7030 puis 2c4fe2728d28b5f8c351a0976a8e8b6bd9d5443e. Les SHA varient entre les passages. Les deux tests navigateur ont réussi en 4,4 secondes avec Chromium 158 fourni par CHROMIUM et le serveur Next de production.

## Ce qui reste à qualifier

Les tests isolés ne prouvent pas le parcours distant de bout en bout. Sur un dépôt jetable protégé, vérifier l’authentification, les restrictions de la GitHub App, le modèle réel, les quatre contrôles dans Docker, le refus d’une fusion avec CI rouge et la PR de revert après fusion. Contrôler ensuite le déploiement correspondant au SHA. Le studio utilise React, Tailwind, Framer Motion et Radix directement. L’aperçu est limité à index.html sans scripts. Le journal est en lecture seule. La version mobile conserve désormais les six derniers échanges, chaque modification démarre de la branche sélectionnée. La gestion des clés et installations reste administrative.
