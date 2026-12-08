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
# Railway's mounted volume is root-owned at first attach/redeploy. Prepare
# durable SQLite paths as root, then permanently drop to the unprivileged app user.
DB_DIR="${RAILWAY_VOLUME_MOUNT_PATH:-/data}"
mkdir -p "$DB_DIR"

set_persistent_db_path() {
  local variable_name="$1"
  local filename="$2"
  local current="${!variable_name:-}"
  local target="$DB_DIR/$filename"
  if [[ -n "$current" && "$current" != "$target" && -f "$current" && ! -e "$target" ]]; then
    mkdir -p "$(dirname "$target")"
    cp -p "$current" "$target"
  fi
  printf -v "$variable_name" '%s' "$target"
  export "$variable_name"
}

set_persistent_db_path FX_APP_DB_PATH fx_app_history.sqlite3
set_persistent_db_path FX_THROTTLE_DB_PATH fx_rate_limits.sqlite3
set_persistent_db_path FX_FORECAST_DB_PATH fx_forecast_history.sqlite3

chown fxapp:fxapp "$DB_DIR"
for DB_PATH in "$FX_APP_DB_PATH" "$FX_THROTTLE_DB_PATH" "$FX_FORECAST_DB_PATH"; do
  DB_PARENT="$(dirname "$DB_PATH")"
  mkdir -p "$DB_PARENT"
  chown fxapp:fxapp "$DB_PARENT"
  for DB_FILE in "$DB_PATH" "$DB_PATH-wal" "$DB_PATH-shm"; do
    if [[ -e "$DB_FILE" ]]; then chown fxapp:fxapp "$DB_FILE"; fi
  done
done

exec python -c 'import os; os.initgroups("fxapp", 10001); os.setgid(10001); os.setuid(10001); os.execvp("uvicorn", ["uvicorn", "app.api_server:app", "--host", "0.0.0.0", "--port", os.environ.get("PORT", "8765"), "--proxy-headers", "--forwarded-allow-ips", "*"])'
