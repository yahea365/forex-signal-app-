#!/usr/bin/env bash
set -euo pipefail

# Shared entrypoint for Railway and Render.
PRIMARY_HOST="elia-trade-production-2bbc5907.up.railway.app"
SECONDARY_HOST="elia-trade-production-fd8166a3.up.railway.app"
PLATFORM_HOST="${RAILWAY_PUBLIC_DOMAIN:-${RENDER_EXTERNAL_HOSTNAME:-$PRIMARY_HOST}}"

# Allow both Railway domains plus the platform-provided hostname.
HOSTS="$PRIMARY_HOST,$SECONDARY_HOST"
if [[ "$PLATFORM_HOST" != "$PRIMARY_HOST" && "$PLATFORM_HOST" != "$SECONDARY_HOST" ]]; then
  HOSTS="$HOSTS,$PLATFORM_HOST"
fi
if [[ -n "${FX_ALLOWED_HOSTS:-}" ]]; then
  HOSTS="$HOSTS,${FX_ALLOWED_HOSTS}"
fi

ORIGINS="https://$PRIMARY_HOST,https://$SECONDARY_HOST,capacitor://localhost"
if [[ "$PLATFORM_HOST" != "$PRIMARY_HOST" && "$PLATFORM_HOST" != "$SECONDARY_HOST" ]]; then
  ORIGINS="$ORIGINS,https://$PLATFORM_HOST"
fi
if [[ -n "${FX_ALLOWED_ORIGINS:-}" ]]; then
  ORIGINS="$ORIGINS,${FX_ALLOWED_ORIGINS}"
fi

export FX_ALLOWED_HOSTS="$HOSTS"
export FX_ALLOWED_ORIGINS="$ORIGINS"
export FX_PUBLIC_BASE_URL="https://$PLATFORM_HOST"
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
