#!/usr/bin/env bash
set -euo pipefail

# Render injects this hostname after creating the web service. Build the
# production allowlists at runtime instead of relying on unsupported YAML
# variable interpolation.
: "${RENDER_EXTERNAL_HOSTNAME:?Render did not provide RENDER_EXTERNAL_HOSTNAME}"

export FX_ALLOWED_HOSTS="${FX_ALLOWED_HOSTS:-$RENDER_EXTERNAL_HOSTNAME}"
export FX_ALLOWED_ORIGINS="${FX_ALLOWED_ORIGINS:-https://$RENDER_EXTERNAL_HOSTNAME,capacitor://localhost}"
export FX_PUBLIC_BASE_URL="${FX_PUBLIC_BASE_URL:-https://$RENDER_EXTERNAL_HOSTNAME}"

exec uvicorn app.api_server:app \
  --host 0.0.0.0 \
  --port "${PORT:-10000}" \
  --proxy-headers \
  --forwarded-allow-ips "*"
