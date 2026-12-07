#!/usr/bin/env python3
"""Build/audit the self-contained Android offline WebView shell without network installers."""
from __future__ import annotations
import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "scripts"))
ANDROID = ROOT / "android-offline-shell"
ASSET_WWW = ANDROID / "app" / "src" / "main" / "assets" / "www"
APP_ID_DEFAULT = "app.forex.signal.analyst"


def prepare_assets(root: Path = ROOT, env: dict[str, str] | None = None) -> dict:
    from generate_native_runtime_config import generate
    from audit_native_bundle import audit_bundle

    source_env = dict(os.environ if env is None else env)
    source_env.setdefault("FX_ANDROID_APP_ID", APP_ID_DEFAULT)
    source_env.setdefault("FX_ANDROID_APP_NAME", "تحلیلگر هوشمند فارکس")
    source_env["FX_NATIVE_OFFLINE_SHELL"] = "true"
    source_env["FX_NATIVE_API_BASE_URL"] = ""
    source_env["FX_ALLOWED_ORIGINS"] = "capacitor://localhost"
    generated = generate(root / "build/native/runtime-config.js", source_env,
                         source_dir=root / "app" / "static")
    if not generated.get("written"):
        return {"ok": False, "generated": generated, "errors": generated.get("errors", [])}
    audit = audit_bundle(root / "build/native/www", root / "build/native/native-bundle.sha256.json")
    if not audit.get("ok"):
        return {"ok": False, "generated": generated, "audit": audit, "errors": audit.get("errors", [])}

    if ASSET_WWW.exists():
        shutil.rmtree(ASSET_WWW)
    ASSET_WWW.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root / "build/native/www", ASSET_WWW)
    index = ASSET_WWW / "index.html"
    html = index.read_text(encoding="utf-8")
    html = html.replace('href="/manifest.webmanifest"', 'href="manifest.webmanifest"')
    html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    index.write_text(html, encoding="utf-8")
    # The Android shell loads only packaged assets; external network access is not granted.
    remaining = re.findall(r'(?:src|href)="/(?:static|manifest)[^"]*', html)
    if remaining:
        return {"ok": False, "generated": generated, "audit": audit,
                "errors": ["مسیر مطلق asset در HTML باقی مانده است: " + ", ".join(remaining)]}
    required = [ASSET_WWW / "index.html", ASSET_WWW / "static" / "runtime-config.js",
                ASSET_WWW / "static" / "api-base.js"]
    missing = [str(p.relative_to(ANDROID)) for p in required if not p.is_file()]
    if missing:
        return {"ok": False, "generated": generated, "audit": audit,
                "errors": ["فایل‌های ضروری Android assets مفقودند: " + ", ".join(missing)]}
    return {"ok": True, "generated": generated, "audit": audit,
            "asset_directory": str(ASSET_WWW),
            "asset_files": sum(1 for p in ASSET_WWW.rglob("*") if p.is_file()),
            "offline_mode": True, "api_base_url": "", "network_installers_invoked": False}


def preflight(android_dir: Path = ANDROID, env: dict[str, str] | None = None) -> dict:
    source = dict(os.environ if env is None else env)
    sdk_raw = source.get("ANDROID_SDK_ROOT") or source.get("ANDROID_HOME") or ""
    sdk = Path(sdk_raw).expanduser() if sdk_raw else None
    gradle = shutil.which("gradle", path=source.get("PATH", ""))
    java = shutil.which("java", path=source.get("PATH", ""))
    gradle_version = None
    java_major = None
    if gradle:
        try:
            proc = subprocess.run([gradle, "--version"], capture_output=True, text=True, timeout=15)
            match = re.search(r"Gradle\s+(\d+)\.(\d+)", proc.stdout + proc.stderr)
            gradle_version = (int(match.group(1)), int(match.group(2))) if match else None
        except (OSError, subprocess.SubprocessError):
            pass
    if java:
        try:
            proc = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=10)
            match = re.search(r'version "(\d+)', proc.stderr + proc.stdout)
            java_major = int(match.group(1)) if match else None
        except (OSError, subprocess.SubprocessError):
            pass
    from audit_android_offline_shell import audit as audit_shell
    shell_audit = audit_shell(ROOT)
    checks = {
        "offline_shell_security_audit": shell_audit.get("status") == "PASS",
        "gradle_project_files": (android_dir / "settings.gradle").is_file() and
                                 (android_dir / "app" / "build.gradle").is_file(),
        "java_17_or_newer": bool(java_major is not None and java_major >= 17),
        "gradle_8_9_or_newer": bool(gradle_version is not None and gradle_version >= (8, 9)),
        "android_sdk_configured": bool(sdk and sdk.is_dir()),
        "android_platform_35": bool(sdk and (sdk / "platforms" / "android-35" / "android.jar").is_file()),
        "android_build_tools": bool(sdk and any(
            all((p / tool).is_file() for tool in (
                ("aapt.exe", "aapt2.exe", "zipalign.exe", "apksigner.bat") if os.name == "nt"
                else ("aapt", "aapt2", "zipalign", "apksigner")))
            for p in (sdk / "build-tools").glob("*") if p.is_dir())) if sdk and sdk.is_dir() else False,
        "offline_web_assets": (android_dir / "app" / "src" / "main" / "assets" / "www" / "index.html").is_file(),
    }
    blockers = [name for name, ok in checks.items() if not ok]
    return {"status": "READY_FOR_BUILD" if not blockers else "BLOCKED",
            "checks": checks, "blockers": blockers,
            "offline_shell_security_audit": shell_audit,
            "gradle_path_found": bool(gradle), "gradle_version": gradle_version,
            "java_major": java_major, "sdk_path_configured": bool(sdk_raw),
            "apk_created": False, "network_installers_invoked": False}


def build(root: Path = ROOT, env: dict[str, str] | None = None, execute: bool = True) -> dict:
    assets = prepare_assets(root, env)
    report = {"status": "BLOCKED", "assets": assets, "preflight": None,
              "build_command_executed": False, "apk": None, "network_installers_invoked": False}
    if not assets.get("ok"):
        report["blockers"] = assets.get("errors", ["آماده‌سازی asset ناموفق بود."])
        return report
    check = preflight(ANDROID, env)
    report["preflight"] = check
    if check["status"] != "READY_FOR_BUILD":
        report["blockers"] = check["blockers"]
        return report
    if not execute:
        report["status"] = "PREFLIGHT_OK_NOT_BUILT"
        report["blockers"] = []
        return report
    source = os.environ if env is None else env
    gradle = shutil.which("gradle", path=source.get("PATH", ""))
    if not gradle:
        report["blockers"] = ["Gradle در PATH محیط ساخت پیدا نشد."]
        return report
    command = [gradle, "--no-daemon", "--offline", "assembleDebug"]
    try:
        proc = subprocess.run(command, cwd=ANDROID, capture_output=True, text=True, timeout=1800)
    except (OSError, subprocess.SubprocessError) as exc:
        report["blockers"] = [f"اجرای Gradle ناموفق بود: {exc}"]
        return report
    report["build_command_executed"] = True
    report["gradle_result"] = {"returncode": proc.returncode,
                               "stdout_tail": proc.stdout[-3000:], "stderr_tail": proc.stderr[-3000:]}
    if proc.returncode != 0:
        report["blockers"] = ["Gradle assembleDebug ناموفق بود؛ خروجی کامل در گزارش ثبت شده است."]
        return report
    apks = list((ANDROID / "app" / "build" / "outputs" / "apk" / "debug").glob("*.apk"))
    if len(apks) != 1:
        report["blockers"] = [f"انتظار دقیقاً یک APK بود؛ تعداد: {len(apks)}"]
        return report
    from audit_android_apk import audit_apk
    sdk_raw = (env or os.environ).get("ANDROID_SDK_ROOT") or (env or os.environ).get("ANDROID_HOME") or ""
    audited = audit_apk(apks[0], APP_ID_DEFAULT + ".debug", Path(sdk_raw) if sdk_raw else None)
    report["apk_audit"] = audited
    report["apk"] = str(apks[0])
    if not audited.get("ok"):
        report["blockers"] = audited.get("errors", ["ممیزی APK ناموفق بود."])
        return report
    report["status"] = "DEBUG_APK_BUILT_AND_AUDITED"
    report["blockers"] = []
    return report


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    result = build(execute=not args.preflight_only)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] in {"PREFLIGHT_OK_NOT_BUILT", "DEBUG_APK_BUILT_AND_AUDITED"} else 2)
