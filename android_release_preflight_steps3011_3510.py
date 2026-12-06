"""Evidence-based Android release preflight for the FX analysis PWA.

This module performs local, read-only inspections. It does not download tools,
contact providers, create/sign/install APKs, deploy services, or submit orders.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

APP_ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
HTTPS_RE = re.compile(r"^https://[^\s]+$", re.I)


def _regular_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def inspect_android_sdk(sdk_root: str | Path | None = None,
                        env: dict[str, str] | None = None) -> dict[str, Any]:
    """Check concrete Android SDK components rather than env-var presence only."""
    e = dict(os.environ if env is None else env)
    raw = str(sdk_root or e.get("ANDROID_SDK_ROOT") or e.get("ANDROID_HOME") or "").strip()
    root = Path(raw).expanduser().resolve() if raw else None
    checks: list[dict[str, str]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "state": "PASS" if ok else "MISSING", "detail": detail})

    if root is None or not root.is_dir():
        for name in ("sdk_root", "adb", "sdkmanager", "android_platform", "build_tools"):
            add(name, False, "Android SDK root not configured or not a directory")
        return {"status": "INCOMPLETE", "sdk_root": None, "checks": checks}

    add("sdk_root", True, "SDK root directory exists")
    adb = root / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
    add("adb", _regular_file(adb), str(adb) if _regular_file(adb) else "platform-tools/adb missing")

    sdkmanagers = [root / "cmdline-tools" / "latest" / "bin" / ("sdkmanager.bat" if os.name == "nt" else "sdkmanager"),
                   root / "tools" / "bin" / ("sdkmanager.bat" if os.name == "nt" else "sdkmanager")]
    sdkmanager = next((p for p in sdkmanagers if _regular_file(p)), None)
    add("sdkmanager", sdkmanager is not None, str(sdkmanager) if sdkmanager else "sdkmanager missing")

    platforms = root / "platforms"
    platform_dirs = sorted((p for p in platforms.glob("android-*") if p.is_dir() and _regular_file(p / "android.jar")),
                           key=lambda p: int(p.name.split("-")[-1]) if p.name.split("-")[-1].isdigit() else -1)
    add("android_platform", bool(platform_dirs), platform_dirs[-1].name if platform_dirs else "no platform android-*/android.jar")

    build_root = root / "build-tools"
    build_dirs = sorted((p for p in build_root.iterdir() if p.is_dir()), key=lambda p: p.name) if build_root.is_dir() else []
    required_tools = ("aapt", "zipalign", "apksigner")
    tool_dir = next((p for p in reversed(build_dirs)
                     if all(_regular_file(p / (tool + (".exe" if os.name == "nt" else ""))) for tool in required_tools)), None)
    add("build_tools", tool_dir is not None,
        f"{tool_dir.name}: aapt/zipalign/apksigner present" if tool_dir else "build-tools missing required aapt, zipalign or apksigner")

    ok = all(x["state"] == "PASS" for x in checks)
    return {"status": "READY_FOR_BUILD_CHECK" if ok else "INCOMPLETE",
            "sdk_root": str(root), "checks": checks,
            "note": "Component presence is not proof of a successful Gradle build or device install."}


def inspect_capacitor_setup(project_dir: str | Path) -> dict[str, Any]:
    """Inspect an explicit Capacitor config and package dependencies, without installing them."""
    root = Path(project_dir).resolve()
    config_path = root / "capacitor.config.json"
    package_path = root / "package.json"
    checks: list[dict[str, str]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "state": "PASS" if ok else "WAIT", "detail": detail})

    config: dict[str, Any] = {}
    if _regular_file(config_path):
        try:
            parsed = json.loads(config_path.read_text(encoding="utf-8"))
            config = parsed if isinstance(parsed, dict) else {}
            add("config_json", isinstance(parsed, dict), "valid JSON object" if isinstance(parsed, dict) else "config must be an object")
        except (OSError, json.JSONDecodeError):
            add("config_json", False, "config is unreadable or invalid JSON")
    else:
        add("config_json", False, "capacitor.config.json not present; example is not active configuration")

    app_id = config.get("appId")
    add("app_id", isinstance(app_id, str) and bool(APP_ID_RE.fullmatch(app_id)),
        "valid reverse-domain appId" if isinstance(app_id, str) and APP_ID_RE.fullmatch(app_id) else "appId missing or invalid")
    web_dir = config.get("webDir")
    web_path = (root / web_dir).resolve() if isinstance(web_dir, str) and web_dir else None
    try:
        web_path.relative_to(root) if web_path else (_ for _ in ()).throw(ValueError("missing webDir"))
        web_ok = bool(web_path and web_path.is_dir() and not web_path.is_symlink()
                       and _regular_file(web_path / "index.html"))
    except ValueError:
        web_ok = False
    add("web_dir", web_ok, "webDir contains index.html" if web_ok else "webDir missing or has no index.html")

    server = config.get("server") if isinstance(config.get("server"), dict) else {}
    server_url = server.get("url")
    url_ok = server_url is None or (isinstance(server_url, str) and bool(HTTPS_RE.fullmatch(server_url)))
    add("server_url_policy", url_ok,
        "no remote URL configured" if server_url is None else "remote URL uses HTTPS" if url_ok else "remote server URL must use HTTPS")
    if server_url:
        add("cleartext_disabled", server.get("cleartext") is not True,
            "cleartext remote mode disabled" if server.get("cleartext") is not True else "cleartext remote mode enabled")

    package: dict[str, Any] = {}
    try:
        p = json.loads(package_path.read_text(encoding="utf-8"))
        package = p if isinstance(p, dict) else {}
    except (OSError, json.JSONDecodeError):
        pass
    deps = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    core_ok = "@capacitor/core" in deps
    cli_ok = "@capacitor/cli" in deps
    android_ok = "@capacitor/android" in deps
    add("capacitor_core_dependency", core_ok, "@capacitor/core declared" if core_ok else "dependency not declared")
    add("capacitor_cli_dependency", cli_ok, "@capacitor/cli declared" if cli_ok else "dependency not declared")
    add("capacitor_android_dependency", android_ok, "@capacitor/android declared" if android_ok else "dependency not declared")

    native_android = root / "android" / "gradlew"
    add("native_android_wrapper", _regular_file(native_android),
        "android/gradlew exists" if _regular_file(native_android) else "native Android platform/wrapper not generated")
    waiting = sum(x["state"] != "PASS" for x in checks)
    return {"status": "PASS" if waiting == 0 else "WAIT", "checks": checks,
            "passed": len(checks) - waiting, "waiting": waiting,
            "note": "Static inspection only; no npm install, cap add, Gradle build or device test was run."}


def android_release_readiness(project_dir: str | Path,
                             sdk_report: dict[str, Any],
                             capacitor_report: dict[str, Any],
                             *, build_evidence_id: str | None = None,
                             device_install_evidence_id: str | None = None,
                             push_evidence_id: str | None = None) -> dict[str, Any]:
    """Strictly separate local preflight from independently evidenced release readiness."""
    root = Path(project_dir).resolve()
    apk_candidates = [root / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk",
                      root / "android" / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"]
    apk_exists = any(_regular_file(p) and p.stat().st_size > 0 for p in apk_candidates)
    requirements = {
        "sdk_components": sdk_report.get("status") == "READY_FOR_BUILD_CHECK",
        "capacitor_native_setup": capacitor_report.get("status") == "PASS",
        "apk_artifact": apk_exists,
        "build_evidence": bool(build_evidence_id),
        "device_install_evidence": bool(device_install_evidence_id),
    }
    missing = [k for k, ok in requirements.items() if not ok]
    # Push is a separate optional feature and is never implied by APK readiness.
    return {"status": "WAIT" if missing else "READY_FOR_INDEPENDENT_RELEASE_REVIEW",
            "apk_candidate_present": apk_exists, "checks": requirements,
            "missing_evidence": missing,
            "push_status": "EVIDENCED" if push_evidence_id else "NOT_TESTED",
            "execution_enabled": False, "deployment_allowed": False, "orders_sent": 0,
            "note": "Even READY_FOR_INDEPENDENT_RELEASE_REVIEW is not production approval; manual security and release review remains required."}


def safety_invariants() -> dict[str, Any]:
    return {"execution_enabled": False, "deployment_allowed": False,
            "orders_sent": 0, "order_submission_capability": False}
