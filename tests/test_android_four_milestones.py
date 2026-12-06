from __future__ import annotations
import json
from pathlib import Path

from scripts.prepare_android_native_project import prepare
from scripts.android_delivery_pipeline import deliver


def owner_env():
    return {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ANDROID_APP_NAME": "FX Analyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    }


def seed_static(root: Path):
    static = root / "app/static"
    static.mkdir(parents=True, exist_ok=True)
    (static / "index.html").write_text('<html><script src="/static/runtime-config.js"></script></html>')


def seed_local_capacitor(root: Path):
    cli = root / "node_modules/.bin/cap"
    cli.parent.mkdir(parents=True)
    cli.write_text("#!/bin/sh\nexit 0\n")
    cli.chmod(0o755)
    for name in ("core", "android", "cli"):
        package = root / "node_modules" / "@capacitor" / name
        package.mkdir(parents=True)
        (package / "package.json").write_text(json.dumps({"name": f"@capacitor/{name}"}))
    seed_static(root)


def test_native_prepare_requires_local_capacitor_and_never_downloads(tmp_path):
    seed_static(tmp_path)
    result = prepare(root=tmp_path, env=owner_env(), add_android=True)
    assert result["status"] == "BLOCKED"
    assert result["network_installers_invoked"] is False
    assert any("محلی نصب نیست" in item for item in result["blockers"])


def test_native_prepare_requires_explicit_opt_in(tmp_path):
    seed_local_capacitor(tmp_path)
    result = prepare(root=tmp_path, env=owner_env(), add_android=False)
    assert result["status"] == "READY_TO_CREATE_NATIVE_PROJECT"
    assert not (tmp_path / "android").exists()
    assert result["network_installers_invoked"] is False


def test_native_prepare_rejects_missing_owner_configuration(tmp_path):
    seed_local_capacitor(tmp_path)
    result = prepare(root=tmp_path, env={}, add_android=True)
    assert result["status"] == "BLOCKED"
    assert not (tmp_path / "android").exists()


def test_delivery_pipeline_stops_before_build_when_owner_inputs_missing(tmp_path):
    result = deliver(root=tmp_path, env={}, install=True, execute_build=True)
    assert result["status"] == "BLOCKED"
    assert result["build"]["status"] == "BLOCKED"
    assert result["apk_audit"] is None
    assert result["device_acceptance"] is None


def test_delivery_pipeline_does_not_install_by_default(tmp_path, monkeypatch):
    import scripts.android_delivery_pipeline as pipeline
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"not reached")
    monkeypatch.setattr(pipeline, "build", lambda **kwargs: {
        "status": "DEBUG_APK_BUILT_UNVERIFIED", "apk": str(apk), "blockers": []})
    monkeypatch.setattr(pipeline, "audit_apk", lambda *args, **kwargs: {
        "ok": True, "signature_verified": True, "sha256": "a" * 64})
    result = deliver(root=tmp_path, env=owner_env(), install=False)
    assert result["status"] == "APK_AUDITED_INSTALL_NOT_REQUESTED"
    assert result["device_acceptance"] is None


def test_delivery_pipeline_requires_real_adb_for_explicit_install(tmp_path, monkeypatch):
    import scripts.android_delivery_pipeline as pipeline
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"not reached")
    sdk = tmp_path / "sdk"
    sdk.mkdir()
    monkeypatch.setattr(pipeline, "build", lambda **kwargs: {
        "status": "DEBUG_APK_BUILT_UNVERIFIED", "apk": str(apk), "blockers": []})
    monkeypatch.setattr(pipeline, "audit_apk", lambda *args, **kwargs: {"ok": True})
    env = {**owner_env(), "ANDROID_SDK_ROOT": str(sdk)}
    result = deliver(root=tmp_path, env=env, install=True)
    assert result["status"] == "BLOCKED"
    assert any("ADB" in item for item in result["blockers"])
