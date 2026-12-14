#!/usr/bin/env bash
# Install or update the Kodo cloud worker on a fresh Ubuntu 24.04 server.
# Run as root:  bash install.sh
# Re-run at any time to pull the latest main and restart the worker.
set -euo pipefail

REPO="enamont94/kodo"
APP_ID="6221498"
INSTALLATION="192982177"
CONF=/etc/kodo
SRC=/opt/kodo

[ "$(id -u)" -eq 0 ] || { echo "Lancer en root : sudo bash install.sh"; exit 1; }

echo "== Paquets (Docker, Git, Python)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq docker.io docker-compose-v2 git python3-jwt python3-cryptography >/dev/null
systemctl enable --now docker >/dev/null

install -d -m 700 "$CONF" /srv/kodo

if [ ! -s "$CONF/kodo-app.pem" ]; then
  echo
  echo "== Clé privée de la GitHub App"
  echo "Colle tout le contenu du fichier .pem (BEGIN ... END), puis Entrée et Ctrl-D :"
  umask 077
  cat > "$CONF/kodo-app.pem"
  grep -q "PRIVATE KEY" "$CONF/kodo-app.pem" || { rm -f "$CONF/kodo-app.pem"; echo "Clé invalide."; exit 1; }
fi
chmod 600 "$CONF/kodo-app.pem"

if [ ! -s "$CONF/worker.env" ]; then
  echo
  echo "== Secrets (rien ne s'affiche pendant la saisie)"
  read -rsp "DATABASE_URL (pooler Supabase, & encodé en %26) : " DATABASE_URL; echo
  read -rsp "REDIS_URL (rediss://...) : " REDIS_URL; echo
  read -rsp "LITELLM_KEY (clé OpenRouter) : " LITELLM_KEY; echo
  umask 077
  cat > "$CONF/worker.env" <<ENV
DATABASE_URL=$DATABASE_URL
REDIS_URL=$REDIS_URL
LITELLM_URL=https://openrouter.ai/api/v1
LITELLM_KEY=$LITELLM_KEY
GITHUB_APP_ID=$APP_ID
FREE_ONLY=true
OPENHANDS_SUPPRESS_BANNER=1
MODELS={"Qwen Coder":{"id":"qwen/qwen3-coder:free","free":true,"rpm":10,"context_bytes":16000}}
PROJECTS={"enamont94/kodo":{"users":["aae671df-3207-4ee1-b2a2-82dfe0e489ca"],"installation":$INSTALLATION,"branches":["main"],"local":false,"models":["Qwen Coder"],"merge":false,"auto_merge":false,"deployments":false,"max_calls":12,"seconds":600,"image":"python:3.12-slim","checks":{"lint":"python -m compileall -q server tests","typecheck":"python -m py_compile server/api.py server/worker.py server/store.py","test":"python -m tabnanny -q server tests","build":"python -m compileall -q ."}}}
ENV
  echo "Configuration écrite dans $CONF/worker.env (modifiable, garder PROJECTS et MODELS identiques à Vercel)."
fi
chmod 600 "$CONF/worker.env"

echo
echo "== Code source (via la GitHub App, jeton temporaire)"
TOKEN=$(python3 - "$APP_ID" "$INSTALLATION" "$CONF/kodo-app.pem" <<'PY'
import json, sys, time, urllib.request
import jwt
app, inst, keyfile = sys.argv[1:4]
now = int(time.time())
assertion = jwt.encode({"iat": now - 60, "exp": now + 480, "iss": app},
                       open(keyfile).read(), algorithm="RS256")
req = urllib.request.Request(
    f"https://api.github.com/app/installations/{inst}/access_tokens",
    method="POST",
    headers={"Authorization": "Bearer " + assertion,
             "Accept": "application/vnd.github+json"})
try:
    print(json.load(urllib.request.urlopen(req, timeout=20))["token"])
except urllib.error.HTTPError as e:
    sys.exit(f"GitHub refuse le jeton ({e.code}). Vérifier l'App ID, la clé et l'installation.")
PY
)
AUTH="Authorization: Basic $(printf 'x-access-token:%s' "$TOKEN" | base64 -w0)"
if [ -d "$SRC/.git" ]; then
  git -C "$SRC" -c http.extraheader="$AUTH" fetch -q origin main
  git -C "$SRC" reset -q --hard origin/main
else
  git -c http.extraheader="$AUTH" clone -q --branch main "https://github.com/$REPO.git" "$SRC" \
    || { echo "Clonage refusé : donner à la GitHub App l'accès Contents (Read) au dépôt $REPO."; exit 1; }
fi
unset TOKEN AUTH

echo
echo "== Image des contrôles et démarrage du worker"
docker pull -q python:3.12-slim >/dev/null
docker compose -f "$SRC/infra/worker/compose.yaml" up -d --build

echo
echo "Worker démarré. Logs :  docker compose -f $SRC/infra/worker/compose.yaml logs -f"
echo "Sur l'écran Connexion de Kodo, cliquer « Vérifier » : « Worker Docker » doit passer à Actif."
