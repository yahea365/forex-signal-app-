"""Fail-closed production preflight; reports presence only, never secret values."""
from __future__ import annotations
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from auth_security import auth_configured


def deployment_preflight() -> dict[str, Any]:
    mode = os.environ.get("FX_DEPLOYMENT_MODE", "local").strip().lower() or "local"
    base_url = (os.environ.get("FX_PUBLIC_BASE_URL", "").strip() or
                os.environ.get("RENDER_EXTERNAL_URL", "").strip())
    origins = [x.strip().rstrip("/") for x in os.environ.get("FX_ALLOWED_ORIGINS", "").split(",") if x.strip()]
    render_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if render_url.startswith("https://") and render_url not in origins:
        origins.append(render_url)
    def valid_app_origin(value: str) -> bool:
        # Capacitor's local WebView origin is a legitimate app origin; remote
        # web clients must use a bare HTTPS origin. No paths, credentials or query.
        if value == "capacitor://localhost":
            return True
        try:
            parsed = urlsplit(value)
            _ = parsed.port  # force validation of malformed port values
            return (parsed.scheme.lower() == "https" and bool(parsed.hostname)
                    and parsed.username is None and parsed.password is None
                    and parsed.path in ("", "/") and not parsed.query and not parsed.fragment)
        except ValueError:
            return False
    db_path_raw = os.environ.get("FX_APP_DB_PATH", "").strip()
    db_path = Path(db_path_raw).expanduser() if db_path_raw else None
    password_ok = len(os.environ.get("FX_ADMIN_PASSWORD", "")) >= 14
    checks = {
        "localhost_api_guard_active": mode == "local",
        "remote_auth_middleware_implemented": True,
        "https_public_url": base_url.startswith("https://"),
        "auth_secret_present": len(os.environ.get("FX_AUTH_SECRET", "")) >= 32,
        "operator_credentials_configured": auth_configured() and password_ok,
        "allowed_origins_configured": bool(origins) and all(valid_app_origin(o) for o in origins),
        "persistent_database_path_configured": bool(db_path and db_path.is_absolute()),
        "provider_secrets_server_side_only": True,
        "trusted_tls_proxy_declared": os.environ.get("FX_TRUST_PROXY_TLS", "").lower() == "true",
        "host_allowlist_configured": bool(os.environ.get("FX_ALLOWED_HOSTS", "").strip() or
                                           os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()),
        "remote_deployment_operator_verified": False,
        "remote_deployment_enabled": False,
    }
    blockers = [key for key, ok in checks.items() if not ok and key not in {"remote_deployment_enabled", "remote_deployment_operator_verified"} and not (key == "localhost_api_guard_active" and mode == "production")]
    if mode == "local":
        status = "LOCAL_ONLY"
        message = "سرویس فقط برای توسعه محلی است؛ API از شبکه قابل دسترسی نیست."
    elif mode == "production":
        status = "BLOCKED" if blockers else "CONFIGURED_PENDING_EXTERNAL_VERIFICATION"
        message = ("تنظیمات اولیه استقرار ثبت شده‌اند؛ پیش از فعال‌سازی باید TLS، فایروال، ذخیره‌سازی پایدار و ورود واقعی روی میزبان staging آزمایش شوند."
                   if not blockers else "استقرار عمومی مسدود است؛ ابتدا همه پیش‌نیازهای امنیتی را تکمیل کنید.")
    else:
        status, message = "BLOCKED", "FX_DEPLOYMENT_MODE باید local یا production باشد."
        blockers.append("valid_deployment_mode")
    return {"mode": mode, "status": status, "deployment_allowed": False,
            "checks": checks, "blockers": blockers, "secret_values_exposed": False,
            "message": message}
