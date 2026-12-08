from __future__ import annotations
import json
from pathlib import Path

from scripts.build_android_offline_shell import ANDROID, ASSET_WWW, build, preflight, prepare_assets

ROOT = Path(__file__).resolve().parents[1]


def test_offline_android_assets_are_built_and_self_contained():
    result = prepare_assets(ROOT, {"FX_ANDROID_APP_ID": "app.forex.signal.analyst"})
    assert result["ok"] is True
    assert result["offline_mode"] is True
    assert result["api_base_url"] == ""
    html = (ASSET_WWW / "index.html").read_text(encoding="utf-8")
    config = (ASSET_WWW / "static" / "runtime-config.js").read_text(encoding="utf-8")
    assert 'location.protocol===\'file:\'' in html
    assert 'src="static/runtime-config.js"' in html
    assert 'src="static/api-base.js"' in html
    assert 'offlineMode": true' in config
    assert 'apiBaseUrl": ""' in config
    assert (ANDROID / "app" / "src" / "main" / "assets" / "www" / "sw.js").is_file()


def test_android_shell_manifest_is_offline_and_requests_no_internet_permission():
    manifest = (ANDROID / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert "android.permission.INTERNET" not in manifest
    assert "android.permission.POST_NOTIFICATIONS" in manifest
    assert 'android:usesCleartextTraffic="false"' in manifest


def test_native_notification_bridge_is_permission_gated_and_local_only():
    java = (ANDROID / "app" / "src" / "main" / "java/app/forex/signal/analyst/MainActivity.java").read_text(encoding="utf-8")
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    assert "@JavascriptInterface" in java
    assert "POST_NOTIFICATIONS" in java
    assert "if (!hasPermission()) return false;" in java
    assert "isPackagedAsset(request.getUrl())" in java
    assert "Uri.decode" in java
    assert "setAllowUniversalAccessFromFileURLs(false)" in java
    assert "setSupportMultipleWindows(false)" in java
    assert "testNativeNotification" in html
    assert "آزمایش اعلان سیگنال" in html
    assert "آزمایش اعلان اخبار" in html
    assert "scheduleNotification" in java
    assert "scheduleNotification" in html


def test_native_shell_preflight_fails_closed_without_sdk_and_gradle():
    result = preflight(ANDROID, env={})
    assert result["status"] == "BLOCKED"
    assert "gradle_8_9_or_newer" in result["blockers"]
    assert "android_sdk_configured" in result["blockers"]
    assert result["apk_created"] is False
    assert result["network_installers_invoked"] is False


def test_build_pipeline_prepares_assets_but_does_not_claim_apk_when_toolchain_missing():
    result = build(ROOT, env={"FX_ANDROID_APP_ID": "app.forex.signal.analyst"}, execute=True)
    assert result["assets"]["ok"] is True
    assert result["status"] == "BLOCKED"
    assert result["apk"] is None
    assert result["build_command_executed"] is False
    assert result["network_installers_invoked"] is False


def test_apk_auditor_accepts_offline_shell_asset_layout(tmp_path):
    import zipfile
    from scripts.audit_android_apk import audit_apk
    fake_apk = tmp_path / "sample.apk"
    with zipfile.ZipFile(fake_apk, "w") as archive:
        archive.writestr("AndroidManifest.xml", b"manifest-placeholder")
        archive.writestr("classes.dex", b"dex-placeholder")
        archive.writestr("assets/www/index.html", b"<!doctype html>")
    result = audit_apk(fake_apk, "app.forex.signal.analyst.debug", sdk=None)
    assert not any("index.html" in error for error in result["errors"])
    assert any("aapt" in error for error in result["errors"])
    assert result["device_install_verified"] is False


def test_offline_shell_security_audit_passes_all_static_controls():
    from scripts.audit_android_offline_shell import audit
    result = audit(ROOT)
    assert result["status"] == "PASS"
    assert result["passed"] == result["total"] == 16
    assert result["scope"].startswith("static source audit only")


def test_offline_shell_security_audit_fails_if_internet_permission_is_added(tmp_path):
    import shutil
    from scripts.audit_android_offline_shell import audit
    target = tmp_path / "project"
    shutil.copytree(ROOT / "android-offline-shell", target / "android-offline-shell")
    manifest_path = target / "android-offline-shell/app/src/main/AndroidManifest.xml"
    manifest = manifest_path.read_text(encoding="utf-8")
    manifest = manifest.replace('<manifest ', '<manifest ', 1).replace(
        '    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />',
        '    <uses-permission android:name="android.permission.INTERNET" />\n'
        '    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />')
    manifest_path.write_text(manifest, encoding="utf-8")
    result = audit(target)
    assert result["status"] == "FAIL"
    assert result["checks"]["no_internet_permission"] is False
    assert "failed check: no_internet_permission" in result["errors"]
