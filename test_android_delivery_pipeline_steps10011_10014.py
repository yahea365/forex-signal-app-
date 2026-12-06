from __future__ import annotations
import json
import zipfile
from pathlib import Path

from scripts.audit_native_bundle import audit_bundle
from scripts.run_android_debug_build import build
from scripts.audit_android_apk import audit_apk
from scripts.install_android_debug_apk import device_acceptance


def _valid_env():
    return {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ANDROID_APP_NAME": "FX Analyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
        "TIINGO_API_KEY": "DO_NOT_LEAK_THIS_SECRET_123456",
    }


def test_native_bundle_audit_writes_hash_manifest(tmp_path):
    web = tmp_path / "www"
    (web / "static").mkdir(parents=True)
    (web / "index.html").write_text('<html><script src="/static/runtime-config.js"></script><script src="/static/app.js"></script></html>')
    (web / "static" / "runtime-config.js").write_text('window.X={"apiBaseUrl":"https://api.example.test"};')
    (web / "static" / "app.js").write_text("console.log('safe')")
    manifest = tmp_path / "bundle.json"
    result = audit_bundle(web, manifest)
    assert result["ok"] is True
    payload = json.loads(manifest.read_text())
    assert len(payload["assets"]) == 3
    assert all(len(item["sha256"]) == 64 for item in payload["assets"])


def test_native_bundle_audit_rejects_missing_local_reference(tmp_path):
    web = tmp_path / "www"
    web.mkdir()
    (web / "index.html").write_text('<script src="/static/missing.js"></script>')
    (web / "static").mkdir()
    (web / "static" / "runtime-config.js").write_text('window.X={"apiBaseUrl":"https://api.example.test"};')
    result = audit_bundle(web)
    assert not result["ok"]
    assert any("موجود نیست" in error for error in result["errors"])


def test_native_bundle_audit_rejects_http_and_secret_patterns(tmp_path):
    web = tmp_path / "www"
    (web / "static").mkdir(parents=True)
    (web / "index.html").write_text('<script src="http://bad.example/app.js"></script>')
    (web / "static" / "runtime-config.js").write_text('window.X={"apiBaseUrl":"https://api.example.test"};')
    (web / "static" / "bad.js").write_text('const access_token="abcdefghijklmnop123456";')
    result = audit_bundle(web)
    assert not result["ok"]
    assert any("HTTP ناامن" in error for error in result["errors"])
    assert any("secret" in error for error in result["errors"])


def test_build_pipeline_fails_closed_when_secrets_or_origin_missing(tmp_path):
    result = build(root=tmp_path, env={}, execute=False)
    assert result["status"] == "BLOCKED"
    assert result["apk"] is None
    assert result["network_installers_invoked"] is False


def test_build_pipeline_never_invokes_network_installer_when_cap_cli_missing(tmp_path):
    (tmp_path / "package.json").write_text('{"scripts":{}}')
    static = tmp_path / "app" / "static"
    static.mkdir(parents=True)
    (static / "index.html").write_text('<script src="/static/runtime-config.js"></script><script src="/static/api-base.js"></script>')
    (static / "api-base.js").write_text("// resolver")
    result = build(root=tmp_path, env=_valid_env(), execute=True)
    assert result["status"] == "BLOCKED"
    assert any("عمداً" in item for item in result["blockers"])
    assert result["network_installers_invoked"] is False


def test_build_pipeline_preflight_stops_when_android_toolchain_is_missing(tmp_path):
    (tmp_path / "node_modules" / ".bin").mkdir(parents=True)
    cap = tmp_path / "node_modules" / ".bin" / "cap"
    cap.write_text("#!/bin/sh\nexit 0\n")
    cap.chmod(0o755)
    (tmp_path / "android").mkdir()
    (tmp_path / "android" / "settings.gradle").write_text("rootProject.name='fx'")
    static = tmp_path / "app" / "static"
    static.mkdir(parents=True)
    (static / "index.html").write_text('<script src="/static/runtime-config.js"></script><script src="/static/api-base.js"></script>')
    (static / "api-base.js").write_text("// resolver")
    result = build(root=tmp_path, env=_valid_env(), execute=False)
    assert result["status"] == "BLOCKED"
    assert result["steps"][0]["written"] is True
    assert result["steps"][1]["ok"] is True
    assert result["steps"][2]["status"] == "BLOCKED"
    assert result["apk"] is None


def test_apk_audit_rejects_non_apk_file(tmp_path):
    candidate = tmp_path / "fake.apk"
    candidate.write_text("not a zip")
    result = audit_apk(candidate, "org.exampleproduct.fxanalyst")
    assert result["ok"] is False
    assert any("معتبر نیست" in error for error in result["errors"])


def test_apk_audit_checks_required_native_entries(tmp_path):
    candidate = tmp_path / "minimal.apk"
    with zipfile.ZipFile(candidate, "w") as archive:
        archive.writestr("AndroidManifest.xml", b"manifest")
        archive.writestr("classes.dex", b"dex")
    result = audit_apk(candidate, "org.exampleproduct.fxanalyst", sdk=None)
    assert result["ok"] is False
    assert any("index.html" in error for error in result["errors"])
    assert result["device_install_verified"] is False


def test_device_acceptance_never_installs_without_explicit_flag(tmp_path, monkeypatch):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"apk")
    adb = tmp_path / "adb"
    adb.write_text("#!/bin/sh\nif [ \"$1\" = devices ]; then echo 'List of devices attached'; echo 'serial123\\tdevice'; fi\n")
    adb.chmod(0o755)
    result = device_acceptance(apk, "org.exampleproduct.fxanalyst", adb, install=False)
    assert result["status"] == "DEVICE_READY_INSTALL_NOT_REQUESTED"
    assert result["device_install_verified"] is False
    assert len(result["steps"]) == 1


def test_device_acceptance_rejects_multiple_devices(tmp_path):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"apk")
    adb = tmp_path / "adb"
    adb.write_text("#!/bin/sh\necho 'List of devices attached'; echo 'one\\tdevice'; echo 'two\\tdevice'\n")
    adb.chmod(0o755)
    result = device_acceptance(apk, "org.exampleproduct.fxanalyst", adb, install=True)
    assert result["status"] == "BLOCKED"
    assert "دقیقاً یک دستگاه" in result["error"]


def test_apk_audit_accepts_matching_package_and_verified_signature(tmp_path):
    apk = tmp_path / "app-debug.apk"
    with zipfile.ZipFile(apk, "w") as archive:
        archive.writestr("AndroidManifest.xml", b"manifest")
        archive.writestr("classes.dex", b"dex")
        archive.writestr("assets/public/index.html", b"<html></html>")
    sdk = tmp_path / "sdk"
    tools = sdk / "build-tools" / "35.0.0"
    tools.mkdir(parents=True)
    aapt = tools / "aapt"
    aapt.write_text("#!/bin/sh\necho \"package: name='org.exampleproduct.fxanalyst' versionCode='1'\"\n")
    signer = tools / "apksigner"
    signer.write_text("#!/bin/sh\nexit 0\n")
    aapt.chmod(0o755)
    signer.chmod(0o755)
    result = audit_apk(apk, "org.exampleproduct.fxanalyst", sdk)
    assert result["ok"] is True
    assert result["signature_verified"] is True
    assert len(result["sha256"]) == 64
    assert result["device_install_verified"] is False


def test_device_acceptance_installs_and_launches_only_after_explicit_opt_in(tmp_path):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"debug apk")
    adb = tmp_path / "adb"
    adb.write_text("""#!/bin/sh
if [ "$1" = "devices" ]; then
  printf 'List of devices attached\\nserial123\\tdevice\\n'
elif [ "$1" = "-s" ] && [ "$3" = "install" ]; then
  echo 'Success'
elif [ "$1" = "-s" ] && [ "$3" = "shell" ]; then
  echo 'Events injected: 1'
else
  exit 3
fi
""")
    adb.chmod(0o755)
    result = device_acceptance(apk, "org.exampleproduct.fxanalyst", adb, install=True)
    assert result["status"] == "DEVICE_INSTALL_AND_LAUNCH_VERIFIED"
    assert result["device_install_verified"] is True
    assert result["launch_verified"] is True
