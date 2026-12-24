# Configuration

## Variables du serveur

| Variable | Requise | Rôle |
|---|---|---|
| `DATABASE_URL` | oui | PostgreSQL, idéalement le pooler Supabase |
| `REDIS_URL` | oui | Redis, `rediss://` en ligne |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | oui | Connexion des utilisateurs (variantes `NEXT_PUBLIC_*` et `SUPABASE_ANON_KEY` acceptées) |
| `WEB_ORIGIN` | oui | Origine publique exacte |
| `GEMINI_API_KEY` | oui | Clé Google AI Studio |
| `GITHUB_APP_ID`, `GITHUB_PRIVATE_KEY` | oui | GitHub App ; ou `GITHUB_KEY_FILE` et `GITHUB_KEY_PASSWORD_FILE` |
| `CRON_SECRET` | conseillée | Authentifie le réveil planifié `/api/cron` ; Vercel l’envoie lui-même |
| `VERCEL_AUTOMATION_BYPASS_SECRET` | non | Permet l’enchaînement des tranches sur une prévisualisation protégée |
| `GEMINI_MODEL` | non | Impose un modèle au lieu du Flash stable le plus récent |
| `KODO_DAILY_CALLS` | non | Plafond quotidien d’appels, 250 par défaut |
| `KODO_SLICE` | non | Durée d’une tranche dans l’API, 280 s par défaut |
| `KODO_RUNNER=github`, `KODO_ALLOW_ACTIONS=1`, `KODO_RUNNER_REPO`, `KODO_RUNNER_INSTALLATION`, `KODO_RUNNER_REF` | non | Exécution sur GitHub Actions |
| `KODO_HOME` | non | Dossier de travail ; dossier temporaire sur Vercel, `.kodo` ailleurs |
| `KODO_PARALLEL` | non | Missions simultanées par worker, 2 par défaut |
| `KODO_IMAGE` | non | Image des missions, `kodo-runner:local` par défaut |
| `KODO_VAULT_KEY` ou `KODO_VAULT_FILE` | non | Clé Fernet des connexions personnelles |
| `VAPID_PUBLIC`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | non | Notifications ; générées et conservées en base sinon |
| `KODO_WEBHOOKS`, `OCR_LANG`, `GITHUB_APP_SLUG` | non | Webhooks signés, langue OCR, lien d’installation |

`KODO_API_URL` est injectée par Vercel dans `web`. Ne pas la définir.

## Projets

[kodo.json](../kodo.json), ou la variable `PROJECTS`, définit qui accède à quoi. `"*"` s’applique à tous les dépôts où la GitHub App est installée ; une entrée nommée en hérite.

| Clé | Rôle |
|---|---|
| `users` | Identifiants Supabase autorisés |
| `installation` | Installation de la GitHub App |
| `branches` | Branches de base autorisées |
| `merge`, `auto_merge` | Autorisent la fusion depuis Kodo, `false` par défaut |
| `max_agent_calls`, `seconds` | Bornes d’une mission |
| `test_commands` | Remplace la détection des tests (pytest, npm) |
| `runner_image` | Image propre au projet |
| `connections` | Services MCP, REST ou OpenAPI en lecture |

Exemple de service :

```json
{"connections": {"Build": {"type": "openapi", "url": "https://service.example.org/openapi.json",
  "read": {"status": {"path": "/status", "url": "https://service.example.org/status", "fields": ["state"], "keywords": ["build"]}}}}}
```

## Limites gratuites

- **Gemini** : seuls les modèles Flash stables sont sélectionnés. Leur gratuité dépend du projet Google : **utiliser une clé dont le projet n’a pas de facturation activée**, Kodo ne peut pas le vérifier. Sur l’offre gratuite, Google peut utiliser les échanges pour améliorer ses produits ; Kodo demande donc un accord par dépôt avant tout envoi de code.
- Quota épuisé : la mission passe en pause et reprend à la réinitialisation.
- **GitHub Actions** : quota mensuel du compte. Kodo ne l’utilise que si `KODO_ALLOW_ACTIONS=1`.
- **Vercel** : la durée des fonctions compte dans l’usage inclus du plan.
