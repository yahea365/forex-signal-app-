#!/usr/bin/env python3
"""Credential-free DNS/TLS/reverse-proxy preflight for an already provisioned host."""
from __future__ import annotations
import json, os, socket, ssl, sys, urllib.error, urllib.request
from urllib.parse import urlsplit


def run(domain: str, expected_ip: str = "", timeout: float = 5.0) -> dict:
    domain = domain.strip().lower().rstrip(".")
    checks: dict[str, bool] = {}
    resolved: list[str] = []
    try:
        for item in socket.getaddrinfo(domain, None, type=socket.SOCK_STREAM):
            ip = item[4][0]
            if ip not in resolved:
                resolved.append(ip)
        checks["dns_resolves"] = bool(resolved)
    except (OSError, UnicodeError, ValueError):
        checks["dns_resolves"] = False

    if expected_ip:
        checks["dns_matches_expected_ip"] = expected_ip in resolved
    else:
        checks["dns_matches_expected_ip"] = True  # no expected IP supplied; not an assertion

    for port in (80, 443):
        ok = False
        for ip in resolved:
            try:
                with socket.create_connection((ip, port), timeout=timeout):
                    ok = True
                    break
            except OSError:
                continue
        checks[f"tcp_{port}_reachable"] = ok

    tls_ok = False
    anonymous_rejected = False
    hsts = False
    status_code = None
    if checks["dns_resolves"]:
        req = urllib.request.Request(f"https://{domain}/api/health", headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as response:
                status_code = response.status
                tls_ok = True
                anonymous_rejected = status_code == 401
                hsts = "max-age=" in response.headers.get("Strict-Transport-Security", "")
        except urllib.error.HTTPError as exc:
            status_code = exc.code
            tls_ok = True  # verified TLS completed even when API correctly rejects anonymous access
            anonymous_rejected = exc.code == 401
            hsts = "max-age=" in exc.headers.get("Strict-Transport-Security", "")
        except (OSError, ssl.SSLError, urllib.error.URLError, TimeoutError, ValueError):
            pass
    checks["public_tls_valid"] = tls_ok
    checks["anonymous_private_api_rejected"] = anonymous_rejected
    checks["hsts_present"] = hsts
    blockers = [key for key, value in checks.items() if not value]
    return {
        "status": "EXTERNAL_PREFLIGHT_PASS" if not blockers else "BLOCKED",
        "domain": domain,
        "resolved_ips": resolved,
        "https_api_status": status_code,
        "checks": checks,
        "blockers": blockers,
        "credentials_used": False,
        "secrets_values_exposed": False,
        "deployment_allowed": False,
        "execution_enabled": False,
        "orders_sent": 0,
        "note": "این پیش‌بررسی DNS/TLS و پاسخ بی‌نام را می‌سنجد؛ ورود مدیر، Provider، backup/restore و پذیرش کامل staging را جایگزین نمی‌کند.",
    }


def main() -> int:
    domain = os.environ.get("FX_DOMAIN", "").strip()
    expected_ip = os.environ.get("FX_EXPECTED_SERVER_IP", "").strip()
    if not domain:
        print("متغیر FX_DOMAIN تنظیم نشده است؛ هیچ بررسی شبکه‌ای انجام نشد.")
        return 2
    result = run(domain, expected_ip)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "EXTERNAL_PREFLIGHT_PASS" else 3

if __name__ == "__main__":
    raise SystemExit(main())
