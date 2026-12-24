# Déploiement

## Vercel

La racine du projet Vercel est celle du dépôt. [vercel.json](../vercel.json) décrit deux services : `web`, seul public, et `app`, interne. `web` relaie `/api/*` après contrôle du chemin et de la méthode.

1. Créer les variables de [configuration.md](configuration.md), les secrets en type **Sensitive**.
2. Ajouter `CRON_SECRET` : `/api/cron` relance toutes les 10 minutes les missions interrompues. Cette fréquence n’est pas acceptée par le plan Hobby ; y mettre une exécution quotidienne.
3. Déployer. Le schéma PostgreSQL est créé ou complété au premier démarrage, avec RLS activé et aucun droit pour `anon` et `authenticated`.
4. Vérifier : `GET /api/health` répond `{"service":"app","ok":true}` et `GET /api/status` décrit chaque service.

## GitHub App

Permissions : Contents et Pull requests en écriture, Metadata en lecture. Facultatives : Checks et Deployments en lecture (suivi de la CI), Actions en écriture (exécution sur GitHub Actions). Installer l’App uniquement sur les dépôts voulus.

## Exécuter commandes et tests

Vercel ne lance aucune commande. Choisir l’une des deux options.

### GitHub Actions

Sans serveur. Exige que la facturation du compte GitHub ne soit pas bloquée.

1. Aucun secret à créer dans GitHub. Le worker s’identifie auprès de Kodo avec un jeton signé par GitHub (OIDC), et `KODO_BROKER` dans `kodo-worker.yml` donne l’adresse de l’API. Dans un autre dépôt, adapter cette adresse et la condition `if`.
2. Variables Vercel : `KODO_RUNNER=github`, `KODO_ALLOW_ACTIONS=1`, `KODO_RUNNER_REPO`, `KODO_RUNNER_INSTALLATION`.
3. Redéployer, puis lancer une mission : le graphe montre l’identifiant du run.

### Serveur dédié

Sur un Ubuntu 24.04 **réservé à Kodo** : `sudo bash infra/worker/install.sh`. Le script installe Docker, demande la clé de la GitHub App et trois secrets, puis démarre le worker. Le relancer met à jour depuis `main`. Un seul worker par machine : il supprime au démarrage les conteneurs de mission orphelins.

## Retour arrière

Le dernier déploiement valide se restaure depuis Vercel (Instant Rollback). Le schéma n’est qu’étendu, jamais réduit : l’ancienne version continue de lire la base.

## Application native

`NEXT_PUBLIC_NATIVE_ORIGIN=https://… npm run native --prefix web` prépare l’export Capacitor. Aucun binaire signé n’est fourni.
