#!/usr/bin/env bash
set -euo pipefail

# Shared entrypoint for Railway and Render.
PUBLIC_HOST="${RAILWAY_PUBLIC_DOMAIN:-${RENDER_EXTERNAL_HOSTNAME:-}}"
if [[ -z "$PUBLIC_HOST" ]]; then
  echo "ERROR: Set Railway public domain or Render external hostname before starting." >&2
  exit 1
fi

export FX_ALLOWED_HOSTS="${FX_ALLOWED_HOSTS:-$PUBLIC_HOST}"
export FX_ALLOWED_ORIGINS="${FX_ALLOWED_ORIGINS:-https://$PUBLIC_HOST,capacitor://localhost}"
export FX_PUBLIC_BASE_URL="${FX_PUBLIC_BASE_URL:-https://$PUBLIC_HOST}"
export FX_DEPLOYMENT_MODE="${FX_DEPLOYMENT_MODE:-production}"
export FX_TRUST_PROXY_TLS="${FX_TRUST_PROXY_TLS:-true}"
export FX_EXECUTION_ENABLED="false"
export FX_DEPLOYMENT_ALLOWED="false"
export FX_APP_DB_PATH="${FX_APP_DB_PATH:-/data/fx_app_history.sqlite3}"
export FX_THROTTLE_DB_PATH="${FX_THROTTLE_DB_PATH:-/data/fx_rate_limits.sqlite3}"

exec uvicorn app.api_server:app \
  --host 0.0.0.0 \
  --port "${PORT:-8765}" \
  --proxy-headers \
  --forwarded-allow-ips "*"
