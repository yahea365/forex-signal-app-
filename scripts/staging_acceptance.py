#!/usr/bin/env python3
"""Run a credential-safe HTTPS staging acceptance flow for the FX PWA.

Required environment variables:
  FX_STAGING_URL, FX_ADMIN_USERNAME, FX_ADMIN_PASSWORD

TLS certificate verification is enabled by urllib's default SSL context. The
script never prints credentials, bearer tokens, response bodies, or provider keys.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


@dataclass
class Result:
    secure_flow_passed: bool
    release_ready: bool
    checks: dict[str, bool]
    provider_states: dict[str, str]
    blockers: list[str]


def _request(opener: Any, base: str, path: str, *, method: str = "GET",
             token: str | None = None, payload: dict | None = None) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=15) as response:
            status = response.status
            raw = response.read(1024 * 1024)
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read(1024 * 1024)
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        body = {}
    if not isinstance(body, dict):
        body = {}
    return status, body


def _no_secret_echo(value: Any) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in {"api_key", "token", "access_token", "secret", "password"}:
                return False
            if key.lower() == "api_key_exposed" and child is not False:
                return False
            if not _no_secret_echo(child):
                return False
    elif isinstance(value, list):
        return all(_no_secret_echo(item) for item in value)
    return True


def run_acceptance(opener: Any, base: str, username: str, password: str) -> Result:
    if not base.startswith("https://"):
        raise ValueError("FX_STAGING_URL must use HTTPS")
    checks: dict[str, bool] = {}
    status, _ = _request(opener, base, "/api/health")
    checks["private_api_rejects_anonymous"] = status == 401

    status, login = _request(opener, base, "/api/auth/login", method="POST",
                             payload={"username": username, "password": password})
    token = login.get("access_token") if status == 200 else None
    checks["login_issues_bearer"] = bool(token and login.get("token_type") == "Bearer")
    if not token:
        return Result(False, False, checks, {}, ["ورود مدیر ناموفق بود؛ جزئیات محرمانه نمایش داده نشد."])

    status, identity = _request(opener, base, "/api/auth/me", token=token)
    checks["identity_matches_operator"] = status == 200 and identity.get("authenticated") is True and identity.get("username") == username

    status, providers = _request(opener, base, "/api/providers/status", token=token)
    checks["provider_status_private_and_secret_safe"] = status == 200 and _no_secret_echo(providers)
    provider_states = {}
    provider_group = providers.get("providers") if isinstance(providers.get("providers"), dict) else providers
    for key, response_key in (("tiingo", "prices"), ("dxy", "dxy"), ("news", "news")):
        item = provider_group.get(response_key) if isinstance(provider_group.get(response_key), dict) else {}
        provider_states[key] = str(item.get("state", "unknown"))

    status, readiness = _request(opener, base, "/api/release/readiness", token=token)
    checks["release_report_private_and_fail_closed"] = (
        status == 200 and _no_secret_echo(readiness)
        and readiness.get("deployment_allowed") is False
        and readiness.get("execution_enabled") is False
        and readiness.get("orders_sent") == 0
    )
    release_ready = bool(readiness.get("release_ready")) if status == 200 else False
    blockers = []
    for item in readiness.get("checks", []) if isinstance(readiness.get("checks"), list) else []:
        if isinstance(item, dict) and item.get("state") != "PASS":
            blockers.append(str(item.get("id", "unknown")))

    status, logout = _request(opener, base, "/api/auth/logout", method="POST", token=token, payload={})
    checks["server_side_logout"] = status == 200 and logout.get("revoked") is True
    status, _ = _request(opener, base, "/api/auth/me", token=token)
    checks["revoked_token_rejected"] = status == 401
    secure_flow_passed = all(checks.values())
    return Result(secure_flow_passed, release_ready, checks, provider_states, blockers)


def main() -> int:
    base = os.environ.get("FX_STAGING_URL", "").strip()
    username = os.environ.get("FX_ADMIN_USERNAME", "")
    password = os.environ.get("FX_ADMIN_PASSWORD", "")
    if not base or not username or not password:
        print("نیازمند FX_STAGING_URL، FX_ADMIN_USERNAME و FX_ADMIN_PASSWORD در محیط امن سرور/اپراتور است.")
        return 2
    if not base.startswith("https://"):
        print("رد شد: آدرس staging باید HTTPS باشد.")
        return 2
    opener = urllib.request.build_opener(NoRedirect())
    try:
        result = run_acceptance(opener, base, username, password)
    except Exception as exc:
        print(f"آزمون staging متوقف شد: {type(exc).__name__}; جزئیات درخواست یا اعتبارنامه چاپ نمی‌شود.")
        return 2
    print("آزمون جریان امن staging:", "موفق" if result.secure_flow_passed else "ناموفق")
    for name, passed in result.checks.items():
        print(f"- {name}: {'PASS' if passed else 'FAIL'}")
    print("وضعیت منابع:", ", ".join(f"{key}={value}" for key, value in result.provider_states.items()))
    print("دروازه انتشار:", "READY" if result.release_ready else "BLOCKED")
    if result.blockers:
        print("موارد نیازمند تکمیل:", ", ".join(result.blockers))
    print("اجرای سفارش خودکار: غیرفعال؛ orders_sent=0")
    return 0 if result.secure_flow_passed and result.release_ready else (3 if result.secure_flow_passed else 1)


if __name__ == "__main__":
    sys.exit(main())
