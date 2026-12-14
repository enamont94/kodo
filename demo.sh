#!/bin/sh
set -eu
cd "$(dirname "$0")"
export KODO_DEMO=1 WEB_ORIGIN=http://localhost:3000
export NEXT_PUBLIC_API_URL=http://localhost:8000 NEXT_PUBLIC_SUPABASE_URL=''
export KODO_HOME="${KODO_DEMO_HOME:-$PWD/.kodo/demo}"
python -c 'from server.store import init; init()'
python -m server.worker &
worker=$!
python -m uvicorn server.api:app --host 127.0.0.1 --port 8000 &
api=$!
trap 'kill "$api" "$worker" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM
cd web
echo "Kodo → http://localhost:3000"
node node_modules/next/dist/bin/next dev --webpack -H 127.0.0.1
