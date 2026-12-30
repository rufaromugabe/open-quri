#!/bin/sh
# Starts demo-api (waiting until the course data volume has its index) and nginx.
set -u
DATA=/data
export INDEX_DB_PATH=$DATA/index.sqlite
export CHAT_DB_PATH=$DATA/chat.sqlite
export MATERIALS_DIR=$DATA/materials
export RECORDINGS_DIR=$DATA/recordings
# Course chat stays offline: no real LLM key is deployed. The placeholder only
# lets demo-api start; chat answers will fail.
export LLM_PROVIDER=gemini
export GEMINI_API_KEY="${GEMINI_API_KEY:-offline-no-key}"
export ANSWER_AGENT_MODEL_NAME="${ANSWER_AGENT_MODEL_NAME:-gemini-3.5-flash-lite}"

# Basic-auth password file: mounted file, or written from the Coolify env var
# OPENQURI_HTPASSWD (an htpasswd line, "user:hash").
if [ ! -s /etc/nginx/htpasswd ] && [ -n "${OPENQURI_HTPASSWD:-}" ]; then
  printf '%s\n' "$OPENQURI_HTPASSWD" > /etc/nginx/htpasswd
  chown root:www-data /etc/nginx/htpasswd 2>/dev/null || true
  chmod 640 /etc/nginx/htpasswd
fi
if [ ! -s /etc/nginx/htpasswd ]; then
  echo "FATAL: no basic-auth password file; refusing to serve without a password" >&2
  exit 1
fi

(
  cd /app/apps/demo-api
  while true; do
    until [ -f "$INDEX_DB_PATH" ]; do sleep 3; done
    /app/.venv/bin/uvicorn src.main:create_app --factory --host 127.0.0.1 --port 8001
    echo "demo-api exited; restarting in 3s" >&2
    sleep 3
  done
) &

exec nginx -g 'daemon off;'
