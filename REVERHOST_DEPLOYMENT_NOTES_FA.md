# Reverhost deployment compatibility — Elia Trade

## Status

This is a compatibility preparation only. It does not create a Reverhost account, deploy the service, provide a public URL, or enable production access.

The Dockerfile now honours the platform-provided `PORT` (default remains 8765) and uses the same port for its local health check. The trusted proxy list remains restricted to loopback by default.

## Hosting constraints to verify

Reverhost's published material is inconsistent: its FastAPI page describes an always-on container, while its pricing/docs pages say Free apps sleep after one hour without traffic. Treat the sleep behaviour as applicable until Reverhost confirms otherwise. Published free-container limits are 256 MB RAM and 0.5 CPU. These limits may be tight for this API and its background data clients.

The current app uses background threads/WebSocket connections and local SQLite paths. Do not assume process uptime or local files are durable across sleep/redeploy/restart. Production history persistence has not been validated on this host.

## Required server-side configuration

Before any public deployment, configure these only in the host's secret/environment settings, never in Git:

- `FX_DEPLOYMENT_MODE=production`
- `FX_TRUST_PROXY_TLS=true`
- `FX_PUBLIC_BASE_URL=https://<actual-app-hostname>`
- `FX_ALLOWED_HOSTS=<actual-app-hostname>`
- `FX_ALLOWED_ORIGINS=https://<actual-app-hostname>`
- `FX_AUTH_SECRET` (at least 32 random characters)
- `FX_ADMIN_USERNAME` and `FX_ADMIN_PASSWORD` (password at least 14 characters)
- `TIINGO_API_TOKEN` for live FX quotes and candles
- `REALMARKETAPI_KEY` for DXY context
- `FC_API_KEY` for the economic calendar

The platform's reverse-proxy IP range must be established before changing `FX_TRUSTED_PROXY_IPS`. Do not trust arbitrary forwarded headers unless the platform guarantees that all requests pass through its proxy and direct container ingress is blocked.

The provider integrations intentionally return WAIT when credentials or valid/fresh data are missing. Never bypass these gates to make a demo signal appear.

## Release gates

1. Confirm account/app availability and exact public hostname.
2. Confirm actual Free plan sleep, memory, CPU and persistent-storage behaviour.
3. Configure the environment variables above securely.
4. Deploy and verify `/healthz`, `/readyz`, TLS, login, authenticated scan, live quote age, candle coverage, DXY and news freshness.
5. Verify the app remains stable under its 256 MB memory limit and after an idle sleep/restart.
6. Only then prepare an online Android client/PWA install link.

Trading execution remains disabled: no orders are sent.
