"""Conservative release gate for the analysis-only FX PWA.

The report is diagnostic only. It never enables deployment, execution, or trading.
External checks remain blocked until a real staging host and device/browser test
provide evidence; configuration presence alone is not treated as acceptance.
"""
from __future__ import annotations
from pathlib import Path
from typing import Any


def build_release_readiness(*, providers: dict[str, Any], market: dict[str, Any],
                            deployment: dict[str, Any], auth_configured: bool,
                            pwa_assets_present: bool, storage_persistent: bool = True, staging_verified: bool = False,
                            device_verified: bool = False) -> dict[str, Any]:
    quote_state = (providers.get("quote_data") or {}).get("state")
    provider_ok = bool(providers.get("all_sources_verified")) and quote_state == "both_pairs_fresh"
    market_ok = bool(market.get("ready"))
    deployment_ok = bool(deployment.get("deployment_allowed")) and deployment.get("status") == "READY"

    checks = [
        {"id": "auth", "label": "احراز هویت مدیر پیکربندی شده", "state": "PASS" if auth_configured else "BLOCKED",
         "detail": "تنظیمات اولیه ورود موجود است." if auth_configured else "اعتبارنامه مدیر و کلید امضای امن هنوز در محیط سرور تنظیم نشده‌اند."},
        {"id": "providers", "label": "منابع واقعی قیمت، DXY و اخبار تأیید شده‌اند", "state": "PASS" if provider_ok else "BLOCKED",
         "detail": "هر سه منبع داده تأیید شده و هر دو جفت قیمت تازه دارند." if provider_ok else "وجود کلید کافی نیست؛ اتصال واقعی منابع و quote تازه هر دو نماد باید تأیید شوند."},
        {"id": "market_readiness", "label": "ورودی‌های لازم برای چهار تحلیل آماده‌اند", "state": "PASS" if market_ok else "BLOCKED",
         "detail": "هر چهار مسیر اسکالپ و سوئینگ آماده‌اند." if market_ok else str(market.get("message") or "داده کافی و معتبر برای تحلیل وجود ندارد؛ خروجی باید WAIT بماند.")},
        {"id": "storage", "label": "پایگاه حساب‌ها روی فضای پایدار ذخیره می‌شود", "state": "PASS" if storage_persistent else "BLOCKED",
         "detail": "مسیر پایگاه داده روی Volume پایدار قرار دارد." if storage_persistent else "در Railway یک Volume با مسیر /data متصل کنید؛ اگر مجوز نوشتن ندارید، تنظیم RAILWAY_RUN_UID=0 را بررسی کنید."},
        {"id": "pwa_assets", "label": "پوسته نصب‌پذیر PWA آماده است", "state": "PASS" if pwa_assets_present else "BLOCKED",
         "detail": "فایل‌های نصب PWA در پروژه موجودند؛ نصب روی دستگاه واقعی هنوز جداگانه بررسی می‌شود." if pwa_assets_present else "فایل‌های ضروری PWA ناقص‌اند."},
        {"id": "staging", "label": "استقرار HTTPS و زیرساخت امن روی staging آزمایش شده", "state": "PASS" if staging_verified else "EXTERNAL",
         "detail": "آزمون staging خارجی تأیید شده است." if staging_verified else "نیازمند دامنه، TLS، فایروال، دیسک پایدار و آزمون روی میزبان واقعی است."},
        {"id": "device", "label": "پذیرش PWA روی گوشی واقعی انجام شده", "state": "PASS" if device_verified else "EXTERNAL",
         "detail": "آزمون نصب و چرخه کاربری روی دستگاه واقعی تأیید شده است." if device_verified else "نیازمند نصب و آزمون ورود، اسکن، تاریخچه، قطع/وصل شبکه و به‌روزرسانی روی گوشی است."},
        {"id": "deployment_gate", "label": "مجوز انتشار عمومی", "state": "PASS" if deployment_ok else "BLOCKED",
         "detail": "preflight انتشار اجازه داده است." if deployment_ok else "انتشار عمومی همچنان عمداً مسدود است؛ preflight به‌تنهایی مجوز انتشار نمی‌دهد."},
    ]
    required_ok = all(item["state"] == "PASS" for item in checks)
    passed = sum(item["state"] == "PASS" for item in checks)
    return {
        "product_mode": "analysis_and_alerts_only",
        "release_ready": required_ok,
        "deployment_allowed": False,
        "execution_enabled": False,
        "orders_sent": 0,
        "summary": {"passed": passed, "total": len(checks), "blocked": sum(x["state"] == "BLOCKED" for x in checks),
                    "external_verification": sum(x["state"] == "EXTERNAL" for x in checks)},
        "checks": checks,
        "message": "نسخه هنوز آماده انتشار عمومی نیست؛ موارد مسدود و آزمون‌های خارجی باید تکمیل شوند." if not required_ok else
                   "چک‌های داخلی و خارجی ثبت‌شده موفق‌اند؛ انتشار همچنان نیازمند تصمیم صریح مالک است.",
    }


def pwa_assets_exist(root: Path) -> bool:
    static = root / "app" / "static"
    required = ("index.html", "manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png")
    return all((static / name).is_file() and (static / name).stat().st_size > 0 for name in required)
