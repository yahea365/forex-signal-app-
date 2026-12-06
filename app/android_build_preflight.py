"""Fail-closed Android packaging preflight; reports facts, never enables release."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]


def _major_version(raw: str) -> int | None:
    match = re.search(r"(?:version\s+)?(?:openjdk\s+)?(\d+)(?:\.\d+)?", raw, re.I)
    if not match:
        return None
    value = int(match.group(1))
    return value


def android_build_preflight(
    *, env: dict[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Inspect local build prerequisites without invoking installers or network access."""
    source = os.environ if env is None else env
    java = which("java")
    node = which("node")
    npm = which("npm")
    gradle = which("gradle")
    sdk_raw = source.get("ANDROID_SDK_ROOT") or source.get("ANDROID_HOME") or ""
    sdk = Path(sdk_raw).expanduser() if sdk_raw.strip() else None

    java_version = None
    if java:
        try:
            proc = subprocess.run([java, "-version"], capture_output=True, text=True, timeout=5)
            java_version = _major_version(proc.stderr + " " + proc.stdout)
        except (OSError, subprocess.SubprocessError):
            pass
    node_version = None
    if node:
        try:
            proc = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=5)
            node_version = _major_version(proc.stdout + " " + proc.stderr)
        except (OSError, subprocess.SubprocessError):
            pass

    sdk_valid = bool(sdk and sdk.is_dir())
    adb = bool(sdk_valid and (sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")).is_file())
    platforms = bool(sdk_valid and any((sdk / "platforms").glob("android-*/android.jar")))
    build_tools_dirs = list((sdk / "build-tools").glob("*") if sdk_valid else [])
    required_build_tools = ("aapt2.exe", "zipalign.exe", "apksigner.bat") if os.name == "nt" else ("aapt2", "zipalign", "apksigner")
    build_tools = any(all((directory / executable).is_file() for executable in required_build_tools)
                      for directory in build_tools_dirs)
    package_json = root / "package.json"
    try:
        import json
        package = json.loads(package_json.read_text(encoding="utf-8")) if package_json.is_file() else {}
    except (OSError, ValueError):
        package = {}
    deps = package.get("dependencies", {}) if isinstance(package, dict) else {}
    dev_deps = package.get("devDependencies", {}) if isinstance(package, dict) else {}
    capacitor_core = "@capacitor/core" in deps or "@capacitor/core" in dev_deps
    capacitor_android = "@capacitor/android" in deps or "@capacitor/android" in dev_deps
    capacitor_cli = "@capacitor/cli" in deps or "@capacitor/cli" in dev_deps
    config_candidates = (root / "capacitor.config.json", root / "build" / "native" / "capacitor.config.json")
    config_path = next((candidate for candidate in config_candidates if candidate.is_file()), config_candidates[0])
    config_valid = False
    app_id = ""
    if config_path.is_file():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            app_id = str(config.get("appId", ""))
            config_valid = bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", app_id)) and not app_id.startswith("com.example.")
        except (OSError, ValueError, AttributeError):
            pass

    wrapper = root / "android" / ("gradlew.bat" if os.name == "nt" else "gradlew")
    wrapper_available = wrapper.is_file() and (os.name == "nt" or os.access(wrapper, os.X_OK))
    installed_capacitor = {
        package_name: (root / "node_modules" / package_name / "package.json").is_file()
        for package_name in ("@capacitor/core", "@capacitor/android", "@capacitor/cli")
    }
    web_bundle = root / "build" / "native" / "www"
    web_bundle_valid = (web_bundle / "index.html").is_file() and (web_bundle / "static" / "runtime-config.js").is_file()
    checks = {
        "java_17_or_newer": bool(java and java_version is not None and java_version >= 17),
        "node_20_or_newer": bool(node and node_version is not None and node_version >= 20),
        "npm_available": bool(npm),
        "android_sdk_configured": sdk_valid,
        "android_platform_tools_adb": adb,
        "android_platform_installed": platforms,
        "android_build_tools_installed": build_tools,
        "gradle_or_wrapper_available": bool(gradle or wrapper_available),
        "capacitor_core_declared": capacitor_core,
        "capacitor_android_declared": capacitor_android,
        "capacitor_cli_declared": capacitor_cli,
        "capacitor_core_installed": installed_capacitor["@capacitor/core"],
        "capacitor_android_installed": installed_capacitor["@capacitor/android"],
        "capacitor_cli_installed": installed_capacitor["@capacitor/cli"],
        "capacitor_config_is_project_specific": config_valid,
        "capacitor_android_project_exists": (root / "android" / "settings.gradle").is_file() or (root / "android" / "settings.gradle.kts").is_file(),
        "native_web_bundle_ready": web_bundle_valid,
    }
    blockers = [key for key, passed in checks.items() if not passed]
    return {
        "status": "READY_FOR_BUILD" if not blockers else "BLOCKED",
        "build_allowed": False,
        "checks": checks,
        "blockers": blockers,
        "versions": {"java_major": java_version, "node_major": node_version},
        "sdk_path_configured": bool(sdk_raw.strip()),
        "capacitor_app_id_present": bool(app_id),
        "capacitor_config_path": str(config_path.relative_to(root)) if config_path.is_file() else None,
        "apk_created": False,
        "device_install_verified": False,
        "network_installers_invoked": False,
        "message": "پیش‌نیازهای محلی ساخت بررسی شدند؛ این گزارش به‌تنهایی مجوز انتشار نیست." if not blockers else "ساخت APK مسدود است؛ پیش‌نیازهای فهرست‌شده باید فراهم شوند.",
    }
