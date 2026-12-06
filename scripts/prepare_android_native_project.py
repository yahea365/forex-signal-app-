#!/usr/bin/env python3
"""Prepare a Capacitor Android project using only already-installed local packages.

No npm/npx/network installer is invoked. Native project creation requires an
explicit --add-android flag after owner configuration has been supplied.
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from generate_native_runtime_config import generate  # noqa: E402
from audit_native_bundle import audit_bundle  # noqa: E402


def prepare(root: Path = ROOT, env: dict[str, str] | None = None, add_android: bool = False) -> dict:
    source_env = dict(os.environ if env is None else env)
    report: dict = {"status": "BLOCKED", "network_installers_invoked": False,
                    "native_project_created": False, "steps": [], "blockers": []}
    cap = root / "node_modules" / ".bin" / ("cap.cmd" if os.name == "nt" else "cap")
    # Generate and audit the owner-configured web bundle before checking the
    # optional local Capacitor toolchain. This makes the offline preview useful
    # even when no native build tools have been installed yet.
    generated = generate(root / "build/native/runtime-config.js", source_env,
                         source_dir=root / "app" / "static")
    report["steps"].append({"name": "owner_config_and_web_bundle", **generated})
    if not generated.get("written"):
        report["blockers"].extend(generated.get("errors", ["تولید تنظیمات ناموفق بود."]))
        return report
    audit = audit_bundle(root / "build/native/www", root / "build/native/native-bundle.sha256.json")
    report["steps"].append({"name": "native_bundle_audit", "ok": audit["ok"],
                            "files": audit.get("files", 0), "errors": audit.get("errors", [])})
    if not audit["ok"]:
        report["blockers"].extend(audit["errors"])
        return report
    if not cap.is_file():
        report["blockers"].append("Capacitor CLI محلی نصب نیست؛ Bundle آفلاین آماده و ممیزی شد، اما ساخت Native متوقف است. نصب خودکار یا دانلود شبکه‌ای انجام نمی‌شود.")
        return report
    for package in ("@capacitor/core", "@capacitor/android", "@capacitor/cli"):
        if not (root / "node_modules" / package / "package.json").is_file():
            report["blockers"].append(f"بسته محلی {package} نصب نیست.")
    if report["blockers"]:
        return report
    android = root / "android"
    settings = android / "settings.gradle"
    settings_kts = android / "settings.gradle.kts"
    if settings.is_file() or settings_kts.is_file():
        report["status"] = "NATIVE_PROJECT_ALREADY_PRESENT"
        report["native_project_created"] = True
        return report
    if not add_android:
        report["status"] = "READY_TO_CREATE_NATIVE_PROJECT"
        report["blockers"] = ["برای ایجاد android/ اجرای صریح با --add-android لازم است."]
        return report
    try:
        proc = subprocess.run([str(cap), "add", "android"], cwd=root, capture_output=True,
                              text=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as exc:
        report["blockers"] = [f"اجرای Capacitor add android ناموفق بود: {exc}"]
        return report
    report["steps"].append({"name": "capacitor_add_android", "returncode": proc.returncode,
                            "stdout_tail": proc.stdout[-3000:], "stderr_tail": proc.stderr[-3000:]})
    if proc.returncode != 0 or not (settings.is_file() or settings_kts.is_file()):
        report["blockers"] = ["Capacitor نتوانست پروژه Native را ایجاد کند."]
        return report
    report["status"] = "NATIVE_PROJECT_CREATED_BUILD_PREFLIGHT_REQUIRED"
    report["native_project_created"] = True
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--add-android", action="store_true", help="با opt-in صریح، پروژه Native را با CLI محلی بساز")
    args = parser.parse_args()
    result = prepare(add_android=args.add_android)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] in {"NATIVE_PROJECT_ALREADY_PRESENT", "NATIVE_PROJECT_CREATED_BUILD_PREFLIGHT_REQUIRED"} else 2)
