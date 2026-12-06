#!/usr/bin/env python3
"""Fail-closed orchestration for a local Capacitor Android debug build."""
from __future__ import annotations
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "scripts"))
from android_build_preflight import android_build_preflight  # noqa: E402
from generate_native_runtime_config import generate  # noqa: E402
from audit_native_bundle import audit_bundle  # noqa: E402


def run(cmd: list[str], cwd: Path, timeout: int = 900) -> dict:
    try:
        proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=timeout)
        return {"command": cmd, "returncode": proc.returncode,
                "stdout_tail": proc.stdout[-4000:], "stderr_tail": proc.stderr[-4000:]}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"command": cmd, "returncode": 127, "error": str(exc)}


def build(root: Path = ROOT, env: dict[str, str] | None = None, execute: bool = True) -> dict:
    source_env = dict(os.environ if env is None else env)
    report: dict = {"status": "BLOCKED", "steps": [], "apk": None, "network_installers_invoked": False}
    offline_shell = source_env.get("FX_NATIVE_OFFLINE_SHELL", "").strip().lower() in {"1", "true", "yes"}
    required = ("FX_ANDROID_APP_ID",) if offline_shell else ("FX_NATIVE_API_BASE_URL", "FX_ANDROID_APP_ID")
    missing = [key for key in required if not source_env.get(key, "").strip()]
    if "capacitor://localhost" not in {x.strip() for x in source_env.get("FX_ALLOWED_ORIGINS", "").split(",")}:
        missing.append("FX_ALLOWED_ORIGINS=capacitor://localhost")
    if offline_shell and source_env.get("FX_NATIVE_API_BASE_URL", "").strip():
        missing.append("FX_NATIVE_API_BASE_URL باید در Offline Shell خالی باشد")
    if missing:
        report["blockers"] = ["تنظیمات مالک پروژه ناقص است: " + ", ".join(missing)]
        return report
    node_modules = root / "node_modules"
    cap_cli = node_modules / ".bin" / ("cap.cmd" if os.name == "nt" else "cap")
    gen = generate(root / "build/native/runtime-config.js", source_env,
                   source_dir=root / "app" / "static")
    report["steps"].append({"name": "generate_web_bundle", **gen})
    if not gen.get("written"):
        report["blockers"] = gen.get("errors", ["تولید web bundle ناموفق بود."])
        return report
    audit = audit_bundle(root / "build/native/www", root / "build/native/native-bundle.sha256.json")
    report["steps"].append({"name": "audit_web_bundle", "ok": audit["ok"], "errors": audit["errors"], "files": audit["files"]})
    if not audit["ok"]:
        report["blockers"] = audit["errors"]
        return report
    if not cap_cli.is_file():
        report["blockers"] = ["Bundle وب آماده و ممیزی شد، اما Capacitor CLI محلی نصب نیست؛ این اسکریپت عمداً npm install یا دانلود شبکه‌ای اجرا نمی‌کند."]
        return report
    android_dir = root / "android"
    if not (android_dir / "settings.gradle").is_file() and not (android_dir / "settings.gradle.kts").is_file():
        report["blockers"] = ["پروژه Native در android/ وجود ندارد؛ ابتدا با نسخه محلی Capacitor، npx cap add android اجرا شود."]
        return report
    native_preflight = android_build_preflight(env=source_env, root=root)
    report["steps"].append({"name": "android_toolchain_preflight", "status": native_preflight["status"],
                            "blockers": native_preflight["blockers"], "versions": native_preflight["versions"]})
    if native_preflight["status"] != "READY_FOR_BUILD":
        report["blockers"] = ["پیش‌نیازهای ساخت Android کامل نیستند: " + ", ".join(native_preflight["blockers"])]
        return report
    # Do not let Gradle Wrapper silently download a distribution during a build.
    wrapper_props = android_dir / "gradle" / "wrapper" / "gradle-wrapper.properties"
    wrapper_distribution_cached = False
    if wrapper_props.is_file():
        import re
        match = re.search(r"distributionUrl=.*gradle-([0-9][^/\\]+?)-(?:all|bin)\.zip", wrapper_props.read_text(encoding="utf-8"))
        gradle_version = match.group(1) if match else None
        gradle_home = Path(source_env.get("GRADLE_USER_HOME", Path.home() / ".gradle"))
        wrapper_distribution_cached = bool(gradle_version and list((gradle_home / "wrapper" / "dists").glob(f"gradle-{gradle_version}-*/*/bin/gradle")))
    wrapper_file = android_dir / ("gradlew.bat" if os.name == "nt" else "gradlew")
    system_gradle = shutil.which("gradle")
    if wrapper_file.is_file() and not wrapper_distribution_cached and not system_gradle:
        report["blockers"] = ["توزیع Gradle در cache محلی موجود نیست و Gradle سراسری هم در دسترس نیست؛ برای جلوگیری از دانلود ضمنی، build متوقف شد."]
        return report
    if not execute:
        report["status"] = "PREFLIGHT_OK_NOT_BUILT"
        report["blockers"] = []
        return report
    sync = run([str(cap_cli), "sync", "android"], root)
    report["steps"].append({"name": "capacitor_sync", **sync})
    if sync["returncode"] != 0:
        report["blockers"] = ["capacitor sync ناموفق بود."]
        return report
    gradlew = android_dir / ("gradlew.bat" if os.name == "nt" else "gradlew")
    if gradlew.is_file() and wrapper_distribution_cached:
        if os.name != "nt" and not os.access(gradlew, os.X_OK):
            report["blockers"] = ["Gradle Wrapper مجوز اجرا ندارد."]
            return report
        gradle_cmd = [str(gradlew), "--no-daemon", "assembleDebug"]
    elif shutil.which("gradle"):
        gradle_cmd = [shutil.which("gradle"), "--no-daemon", "assembleDebug"]
    else:
        report["blockers"] = ["Gradle و Gradle Wrapper پیدا نشدند."]
        return report
    gradle_result = run(gradle_cmd, android_dir, timeout=1800)
    report["steps"].append({"name": "gradle_assemble_debug", **gradle_result})
    if gradle_result["returncode"] != 0:
        report["blockers"] = ["Gradle assembleDebug ناموفق بود."]
        return report
    candidates = sorted(android_dir.glob("app/build/outputs/apk/debug/*.apk"))
    if len(candidates) != 1:
        report["blockers"] = [f"انتظار یک APK آزمایشی بود؛ تعداد پیدا شده: {len(candidates)}"]
        return report
    report["apk"] = str(candidates[0])
    report["status"] = "DEBUG_APK_BUILT_UNVERIFIED"
    report["blockers"] = []
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-only", action="store_true", help="فقط بررسی کن و build اجرا نکن")
    args = parser.parse_args()
    result = build(execute=not args.preflight_only)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] in {"PREFLIGHT_OK_NOT_BUILT", "DEBUG_APK_BUILT_UNVERIFIED"} else 2)
