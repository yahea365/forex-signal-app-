#!/usr/bin/env python3
"""Static security and packaging audit for the standalone offline Android shell."""
from __future__ import annotations
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "android-offline-shell"
MANIFEST = ANDROID / "app/src/main/AndroidManifest.xml"
JAVA = ANDROID / "app/src/main/java/app/forex/signal/analyst/MainActivity.java"
HTML = ANDROID / "app/src/main/assets/www/index.html"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def audit(root: Path = ROOT) -> dict:
    android = root / "android-offline-shell"
    manifest_path = android / "app/src/main/AndroidManifest.xml"
    java_path = android / "app/src/main/java/app/forex/signal/analyst/MainActivity.java"
    html_path = android / "app/src/main/assets/www/index.html"
    checks: dict[str, bool] = {}
    errors: list[str] = []
    evidence: dict[str, str] = {}

    try:
        manifest_bytes = manifest_path.read_bytes()
        manifest = ET.fromstring(manifest_bytes)
        permissions = {node.attrib.get(ANDROID_NS + "name", "") for node in manifest.findall("uses-permission")}
        app = manifest.find("application")
        activity = app.find("activity") if app is not None else None
        checks["no_internet_permission"] = "android.permission.INTERNET" not in permissions
        checks["only_notification_runtime_permission"] = permissions <= {"android.permission.POST_NOTIFICATIONS"}
        checks["cleartext_disabled"] = app is not None and app.attrib.get(ANDROID_NS + "usesCleartextTraffic") == "false"
        checks["backup_disabled"] = app is not None and app.attrib.get(ANDROID_NS + "allowBackup") == "false"
        checks["single_exported_launcher_activity"] = (
            activity is not None and activity.attrib.get(ANDROID_NS + "exported") == "true"
            and len(app.findall("activity")) == 1
        )
        evidence["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
    except (OSError, ET.ParseError) as exc:
        errors.append(f"manifest unreadable/invalid: {exc}")

    try:
        java_bytes = java_path.read_bytes()
        java = java_bytes.decode("utf-8")
        required = {
            "external_navigation_blocked": "return !isPackagedAsset" in java,
            "path_traversal_guard": '"..".equals(segment)' in java and "Uri.decode" in java,
            "universal_file_access_disabled": "setAllowUniversalAccessFromFileURLs(false)" in java,
            "file_url_js_access_disabled": "setAllowFileAccessFromFileURLs(false)" in java,
            "mixed_content_disabled": "MIXED_CONTENT_NEVER_ALLOW" in java,
            "multiple_windows_disabled": "setSupportMultipleWindows(false)" in java,
            "notification_permission_gate": "if (!hasPermission()) return false;" in java,
            "local_notification_only": "NotificationManager" in java and "showNotification" in java,
        }
        checks.update(required)
        evidence["java_sha256"] = hashlib.sha256(java_bytes).hexdigest()
    except OSError as exc:
        errors.append(f"MainActivity unreadable: {exc}")

    try:
        html_bytes = html_path.read_bytes()
        html = html_bytes.decode("utf-8")
        checks["offline_runtime_config_present"] = 'offlineMode": true' in html or "runtime-config.js" in html
        checks["no_remote_script_or_frame"] = not bool(re.search(
            r"<(?:script|iframe)\b[^>]*(?:src|href)\s*=\s*['\"]https?://", html, re.I))
        checks["native_notification_ui_present"] = "testNativeNotification" in html
        evidence["index_sha256"] = hashlib.sha256(html_bytes).hexdigest()
    except OSError as exc:
        errors.append(f"packaged index unreadable: {exc}")

    failures = [name for name, passed in checks.items() if not passed]
    errors.extend(f"failed check: {name}" for name in failures)
    return {
        "status": "PASS" if not errors and checks and all(checks.values()) else "FAIL",
        "checks": checks,
        "passed": sum(checks.values()),
        "total": len(checks),
        "errors": errors,
        "evidence": evidence,
        "scope": "static source audit only; not Android compilation, APK inspection, or device testing",
    }


if __name__ == "__main__":
    result = audit()
    output = ROOT / "ANDROID_OFFLINE_SHELL_SECURITY_AUDIT_2026-12-06.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 2)
