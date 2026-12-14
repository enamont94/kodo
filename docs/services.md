# Vercel Services · configuration proposée

Le projet Vercel doit utiliser la racine du dépôt. [Vercel Services](https://vercel.com/docs/services) est en bêta. Les deux builds partagent la table de routage de [vercel.json](../vercel.json).

| Service | Racine | Visibilité | Appels |
|---|---|---|---|
| web | web | Seule destination publique, toutes les URL | Route Handler Next.js vers app |
| app | . | FastAPI interne, point d’entrée server.api:app | PostgreSQL, Redis, Supabase Auth et fournisseurs autorisés externes |

Le navigateur demande des URL de même origine comme /api/studio. Le [Route Handler](../web/app/api/[...path]/route.ts) vérifie le chemin et la méthode avant d’appeler /studio sur app. Il relaie les jetons d’accès et le flux SSE sans les mettre en cache. Les appels sans préfixe et les routes de documentation FastAPI restent inaccessibles. Le webhook autorisé utilise /api/hooks/nom et exige une signature. La seule [liaison](https://vercel.com/docs/services/bindings), KODO_API_URL, est injectée par Vercel dans web à l’exécution. Ne jamais la définir à la main ni l’exposer à Next côté client. KODO_LOCAL_API sert exclusivement à la démo autonome hors Vercel.

## Vérification locale

Installer Git, Python 3.12, Node, les dépendances de requirements-demo.txt et celles de web avec npm ci. Depuis la racine, dans deux terminaux partageant le même KODO_HOME absolu, lancer les commandes suivantes. Utiliser uniquement des données de test.

```sh
export KODO_DEMO=1 KODO_HOME="$PWD/.kodo/vercel-demo"
python -m server.worker
```

```sh
export KODO_DEMO=1 KODO_HOME="$PWD/.kodo/vercel-demo"
npx vercel dev --local --listen 127.0.0.1:3000
```

Le test HTTP GET /api/health doit renvoyer le service app. Tester aussi /api/studio, la création d’une mission et /api/jobs/ID/events. GET /studio et /api/docs doivent renvoyer 404. Exécuter les tests navigateur depuis web avec npm test après installation de Chromium via Playwright. Le paramètre devCommand permet à Next d’écouter sur le port local choisi par Vercel.

## Hébergement

- Sur Vercel, activer les variables Supabase publiques et les secrets serveur de la configuration. En ligne, les environnements preview et production refusent le mode démo. Sans identifiants, le contrôle de santé peut réussir alors que les missions restent inaccessibles. Isoler les bases, files et identités entre prévisualisation et production.
- Utiliser un worker Linux distinct avec requirements-worker.txt, Git et Docker. Il partage DATABASE_URL, REDIS_URL, PROJECTS, MODELS et la politique des services avec app. Il conserve son espace de travail sur disque persistant. L’API lit dans PostgreSQL une projection des fichiers filtrés, limitée à 1 Mo par mission. Utiliser un volume persistant commun si plusieurs workers sont déployés. Ne pas monter la clé privée GitHub App sur le frontend.
- Pour les services privés supplémentaires, définir des URL accessibles depuis l’environnement appelant. Un Ollama sur le poste du développeur n’est pas accessible à Vercel. Activer EMBED_MODEL sur l’API uniquement si elle peut joindre le serveur local de confiance. La lecture OCR des images nécessite Tesseract dans le runtime de l’API. Sans binaire elle échoue explicitement. Les alertes Web Push nécessitent VAPID. Seule la dernière souscription de chaque utilisateur est conservée.
- Pour Capacitor, utiliser NEXT_PUBLIC_NATIVE_ORIGIN avec l’origine HTTPS de web lors de npm run native. Les fichiers client se trouvent dans web/out. Le proxy reste sur Vercel. Prévoir une politique CORS pour les origines natives avant distribution. Aucun binaire iOS ou Android signé n’est fourni.

## Connexions

Chaque entrée de PROJECTS peut définir context (règles, dépendances, environnements, décisions non sensibles) et connections. Les services proposés sont administrés côté serveur. Un utilisateur peut connecter ou révoquer un endpoint autorisé et sélectionner les lectures pour chaque demande. Les clés personnelles sont chiffrées avec Fernet. Fournir KODO_VAULT_KEY via un gestionnaire de secrets ou KODO_VAULT_FILE via un fichier protégé, identique sur l’API et le worker.

Exemple de politique OpenAPI fictive à remplacer par le service choisi.

```json
{
  "connections": {
    "Build": {
      "type": "openapi",
      "url": "https://service.example.org/openapi.json",
      "read": {
        "status": {
          "path": "/status",
          "url": "https://service.example.org/status",
          "fields": ["state"],
          "keywords": ["build", "déploiement"]
        }
      }
    }
  }
}
```

Les adaptateurs REST, OpenAPI et MCP utilisent uniquement les URL et paramètres autorisés. MCP requiert tools/list, des outils marqués readOnlyHint et une sortie structuredContent. OAuth prend en charge client_credentials uniquement. Pas de flux OAuth interactif par fournisseur. Aucune action automatique de paiement, DNS ou migration. Un webhook signé peut mettre à jour le graphe pour un SHA déjà associé à la mission. Configurer KODO_WEBHOOKS avec des entrées nommées contenant repo et file pour la clé HMAC. Envoyer un JSON job, sha, state avec les en-têtes X-Kodo-Time (secondes Unix) et X-Kodo-Signature (HMAC-SHA256 hexadécimal du timestamp, d’un point et du corps brut).

## Écran Connexion

Kodo s’ouvre toujours sur l’écran **Connexion** ([connect.tsx](../web/app/connect.tsx)). Il lit `GET /api/status`, public et sans secret, qui indique pour chaque service s’il est prêt : Supabase Auth, PostgreSQL, Redis, PROJECTS, MODELS, GitHub App et le worker (battement Redis toutes les 15 s). Le studio n’est accessible que lorsque tous les services requis sont prêts et, hors démo, après connexion ou création de compte Supabase. L’URL Supabase et la clé anon, publiques par conception, sont transmises par ce statut : il suffit de définir l’URL (`SUPABASE_URL` ou `NEXT_PUBLIC_SUPABASE_URL`) et la clé publique (`SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_ANON_KEY` ou leurs variantes `NEXT_PUBLIC_*`), sans rebuild du frontend. L’entrée **Connexion** du panneau latéral rouvre cet écran.

## Worker cloud

Le worker a besoin d’un démon Docker pour isoler chaque contrôle : il tourne donc sur un petit serveur Ubuntu 24.04 (Hetzner, DigitalOcean, Scaleway…), pas sur Vercel. [infra/worker/install.sh](../infra/worker/install.sh) installe Docker, demande la clé `.pem` de la GitHub App et les trois secrets (`DATABASE_URL`, `REDIS_URL`, `LITELLM_KEY`), clone le dépôt privé avec un jeton temporaire de la GitHub App, puis démarre [compose.yaml](../infra/worker/compose.yaml) avec redémarrage automatique. Les secrets restent dans `/etc/kodo` (mode 600). Relancer le script met le worker à jour depuis `main`.

Le conteneur du worker accède au socket Docker de l’hôte : réserver ce serveur à Kodo. Les conteneurs de contrôle restent sans réseau, en lecture seule et sans privilèges.

## Worker gratuit sur GitHub Actions

Avec `KODO_RUNNER=github`, l’API déclenche le workflow [kodo-worker.yml](../.github/workflows/kodo-worker.yml) à chaque mission mise en file, approuvée ou fusionnée. Le runner exécute toutes les missions prêtes (`python -m server.worker --drain`), puis s’arrête après 25 s d’inactivité. Les contrôles restent isolés dans Docker sur le runner. Coût : quota gratuit GitHub Actions (2 000 minutes par mois pour un dépôt privé sur le plan Free).

À configurer :
- GitHub App : permission **Actions** en lecture et écriture, en plus de Contents et Pull requests.
- Vercel : `GITHUB_PRIVATE_KEY` (contenu du `.pem`, Sensitive), `KODO_RUNNER=github`, `KODO_RUNNER_REPO`, `KODO_RUNNER_INSTALLATION`, `GITHUB_APP_SLUG`.
- Secrets Actions du dépôt : `DATABASE_URL`, `REDIS_URL`, `LITELLM_KEY`, `KODO_APP_PRIVATE_KEY`.

## Plusieurs dépôts

Dans `PROJECTS` (ou [kodo.json](../kodo.json) quand la variable est absente), l’entrée `"*"` est un modèle appliqué à **chaque dépôt où la GitHub App est installée**, sur sa branche par défaut. Les entrées nommées héritent de ce modèle et le précisent (branches, contrôles). Pour ajouter un dépôt, cocher le dépôt dans l’installation de la GitHub App (lien « Ajouter un dépôt GitHub » du studio) ; il apparaît en moins d’une minute. La détection exige la clé privée de l’App côté API.
