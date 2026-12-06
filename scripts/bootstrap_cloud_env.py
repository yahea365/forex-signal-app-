#!/usr/bin/env python3
"""Create a local-only cloud deployment .env; never prints generated secrets."""
from __future__ import annotations
import getpass, os, re, secrets, string
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / ".env"

def valid_domain(value: str) -> bool:
    if len(value) > 253 or value.startswith(".") or value.endswith("."):
        return False
    labels = value.split(".")
    return len(labels) >= 2 and all(
        1 <= len(label) <= 63 and re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?", label)
        for label in labels
    )

def main() -> int:
    if TARGET.exists():
        print("متوقف: فایل .env از قبل وجود دارد؛ برای جلوگیری از بازنویسی secretها آن را تغییر ندادم.")
        return 2
    domain = input("دامنه‌ای که DNS آن به سرور ابری اشاره می‌کند (مثلاً fx.example.com): ").strip().lower()
    if not valid_domain(domain):
        print("دامنه معتبر نیست.")
        return 2
    username = input("نام کاربری مدیر (حداقل 3 نویسه): ").strip()
    if len(username) < 3 or any(c in username for c in "\r\n= "):
        print("نام کاربری نامعتبر است.")
        return 2
    alphabet = string.ascii_letters + string.digits + "-_!@#%"
    password = "".join(secrets.choice(alphabet) for _ in range(32))
    auth_secret = secrets.token_hex(48)
    lines = [
        "# Generated locally. Never commit, upload, or share this file.",
        f"FX_DOMAIN={domain}",
        "FX_DEPLOYMENT_MODE=production",
        f"FX_PUBLIC_BASE_URL=https://{domain}",
        f"FX_ALLOWED_HOSTS={domain}",
        f"FX_ALLOWED_ORIGINS=https://{domain}",
        "FX_TRUST_PROXY_TLS=true",
        f"FX_AUTH_SECRET={auth_secret}",
        f"FX_ADMIN_USERNAME={username}",
        f"FX_ADMIN_PASSWORD={password}",
        "FX_APP_DB_PATH=/var/lib/fxapp/fx_app_history.sqlite3",
        "# Provider credentials are intentionally blank; set them in a secret manager on the host.",
        "TIINGO_API_TOKEN=",
        "REALMARKETAPI_KEY=",
        "FC_API_KEY=",
    ]
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8")
    TARGET.chmod(0o600)
    print(f"فایل محرمانه ساخته شد: {TARGET}")
    print("گذرواژه مدیر فقط همین یک‌بار نمایش داده می‌شود؛ آن را در password manager امن ذخیره کنید:")
    print(password)
    print("هیچ کلید provider تولید یا تنظیم نشده است. برای اتصال زنده باید کلید مجاز را مستقیماً در secret manager میزبان وارد کنید.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
