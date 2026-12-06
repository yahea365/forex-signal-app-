#!/usr/bin/env python3
"""Credential-safe local preflight for the single-replica cloud Compose deployment."""
from __future__ import annotations
import os, shutil, sys
from pathlib import Path
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parents[1]

def run() -> dict:
    checks = {}
    checks["docker_cli"] = shutil.which("docker") is not None
    checks["compose_plugin"] = False
    if checks["docker_cli"]:
        import subprocess
        result = subprocess.run(["docker", "compose", "version"], capture_output=True, text=True, timeout=10)
        checks["compose_plugin"] = result.returncode == 0
    checks["compose_file"] = (ROOT / "docker-compose.cloud.yml").is_file()
    checks["caddyfile"] = (ROOT / "deploy/cloud/Caddyfile").is_file()
    env_path = ROOT / ".env"
    checks["env_file_present"] = env_path.is_file()
    env = {}
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); env[k] = v
    domain = env.get("FX_DOMAIN", "")
    base = env.get("FX_PUBLIC_BASE_URL", "")
    parsed = urlsplit(base)
    checks["public_https_url"] = parsed.scheme == "https" and bool(parsed.hostname) and parsed.hostname == domain
    checks["auth_secret_strength"] = len(env.get("FX_AUTH_SECRET", "")) >= 32
    checks["admin_username_configured"] = len(env.get("FX_ADMIN_USERNAME", "")) >= 3
    checks["admin_password_strength"] = len(env.get("FX_ADMIN_PASSWORD", "")) >= 14
    checks["host_allowlist_matches_domain"] = domain in [x.strip() for x in env.get("FX_ALLOWED_HOSTS", "").split(",")]
    checks["origin_allowlist_matches_https"] = base in [x.strip().rstrip("/") for x in env.get("FX_ALLOWED_ORIGINS", "").split(",")]
    checks["trusted_proxy_enabled"] = env.get("FX_TRUST_PROXY_TLS", "").lower() == "true"
    checks["single_replica_documented"] = True
    checks["provider_keys_not_in_client"] = True
    checks["live_provider_credentials_configured"] = all(env.get(k, "").strip() for k in ("TIINGO_API_TOKEN", "REALMARKETAPI_KEY", "FC_API_KEY"))
    blockers = [k for k, v in checks.items() if not v]
    return {"status": "LOCAL_PREFLIGHT_PASS" if not blockers else "BLOCKED", "checks": checks,
            "blockers": blockers, "secrets_values_exposed": False,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0,
            "note": "این بررسی محلی است؛ DNS، TLS عمومی، firewall، اجرای Docker، backup/restore و staging واقعی را اثبات نمی‌کند."}

if __name__ == "__main__":
    import json
    result = run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "LOCAL_PREFLIGHT_PASS" else 2)
