#!/usr/bin/env python3
"""Verify APK structure, package identity, signature and SHA-256 without installing it."""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path


def audit_apk(apk: Path, expected_app_id: str, sdk: Path | None = None, require_internet: bool = False) -> dict:
    errors: list[str] = []
    apk = apk.resolve()
    if not apk.is_file():
        return {"ok": False, "errors": ["APK پیدا نشد."], "apk": str(apk)}
    if not zipfile.is_zipfile(apk):
        return {"ok": False, "errors": ["فایل خروجی ZIP/APK معتبر نیست."], "apk": str(apk)}
    with zipfile.ZipFile(apk) as archive:
        names = set(archive.namelist())
        if "AndroidManifest.xml" not in names: errors.append("AndroidManifest.xml در APK وجود ندارد.")
        if not any(name.startswith("classes") and name.endswith(".dex") for name in names): errors.append("فایل DEX در APK وجود ندارد.")
        bundled_index = ("assets/public/index.html" in names or "assets/www/index.html" in names)
        if not bundled_index:
            errors.append("صفحه index.html در مسیر assets/public یا assets/www بسته‌بندی نشده است.")
        bad = archive.testzip()
        if bad: errors.append(f"CRC فایل داخل APK نامعتبر است: {bad}")
    build_tools = sorted((sdk / "build-tools").glob("*") if sdk and sdk.is_dir() else [], reverse=True)
    aapt = next((d / ("aapt.exe" if __import__('os').name == 'nt' else "aapt") for d in build_tools
                 if (d / ("aapt.exe" if __import__('os').name == 'nt' else "aapt")).is_file()), None)
    apksigner = next((d / ("apksigner.bat" if __import__('os').name == 'nt' else "apksigner") for d in build_tools
                      if (d / ("apksigner.bat" if __import__('os').name == 'nt' else "apksigner")).is_file()), None)
    package = None
    if aapt:
        proc = subprocess.run([str(aapt), "dump", "badging", str(apk)], capture_output=True, text=True, timeout=20)
        import re
        match = re.search(r"^package: name='([^']+)'", proc.stdout, re.M)
        package = match.group(1) if match else None
        if proc.returncode != 0 or package != expected_app_id:
            errors.append("شناسه package با شناسه مورد انتظار یکسان نیست.")
        if require_internet:
            permissions = subprocess.run([str(aapt), "dump", "permissions", str(apk)],
                                         capture_output=True, text=True, timeout=20)
            if permissions.returncode != 0 or "android.permission.INTERNET" not in permissions.stdout:
                errors.append("مجوز INTERNET در APK آنلاین وجود ندارد؛ اتصال به سرور ممکن نیست.")
    else:
        errors.append("ابزار aapt برای تأیید package name موجود نیست.")
    signature_verified = False
    if apksigner:
        proc = subprocess.run([str(apksigner), "verify", "--verbose", str(apk)], capture_output=True, text=True, timeout=30)
        signature_verified = proc.returncode == 0
        if not signature_verified: errors.append("امضای APK توسط apksigner تأیید نشد.")
    else:
        errors.append("ابزار apksigner موجود نیست.")
    digest = hashlib.sha256(apk.read_bytes()).hexdigest()
    return {"ok": not errors, "errors": errors, "apk": str(apk), "size_bytes": apk.stat().st_size,
            "sha256": digest, "package_name": package, "signature_verified": signature_verified,
            "device_install_verified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--app-id", required=True)
    parser.add_argument("--sdk", type=Path, default=None)
    parser.add_argument("--require-internet", action="store_true",
                        help="Require INTERNET permission for the online flavor.")
    args = parser.parse_args()
    result = audit_apk(args.apk, args.app_id, args.sdk, require_internet=args.require_internet)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["ok"] else 2)
