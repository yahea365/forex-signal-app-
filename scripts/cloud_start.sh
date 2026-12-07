#!/usr/bin/env bash
set -euo pipefail

# Shared entrypoint for Railway and Render.
PUBLIC_HOST="${RAILWAY_PUBLIC_DOMAIN:-${RENDER_EXTERNAL_HOSTNAME:-elia-trade-production-2bbc5907.up.railway.app}}"

# Always include the actual public hostname, even if an older/stale allowlist
# was injected by the hosting platform.
export FX_ALLOWED_HOSTS="${FX_ALLOWED_HOSTS:+${FX_ALLOWED_HOSTS},}${PUBLIC_HOST}"
export FX_ALLOWED_ORIGINS="${FX_ALLOWED_ORIGINS:+${FX_ALLOWED_ORIGINS},}https://${PUBLIC_HOST},capacitor://localhost"
export FX_PUBLIC_BASE_URL="https://${PUBLIC_HOST}"
export FX_DEPLOYMENT_MODE="production"
export FX_TRUST_PROXY_TLS="true"
export FX_EXECUTION_ENABLED="false"
export FX_DEPLOYMENT_ALLOWED="false"
export FX_APP_DB_PATH="${FX_APP_DB_PATH:-/data/fx_app_history.sqlite3}"
export FX_THROTTLE_DB_PATH="${FX_THROTTLE_DB_PATH:-/data/fx_rate_limits.sqlite3}"

exec uvicorn app.api_server:app \
  --host 0.0.0.0 \
  --port "${PORT:-8765}" \
  --proxy-headers \
  --forwarded-allow-ips "*"
