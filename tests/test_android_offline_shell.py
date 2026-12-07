from __future__ import annotations
import json
from pathlib import Path

from scripts.generate_native_runtime_config import generate, validate_native_config
from scripts.audit_native_bundle import audit_bundle


def offline_env():
    return {
        "FX_NATIVE_OFFLINE_SHELL": "true",
        "FX_ANDROID_APP_ID": "app.forex.signal.analyst",
        "FX_ANDROID_APP_NAME": "تحلیلگر هوشمند فارکس",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    }


def test_offline_shell_config_does_not_require_or_invent_backend():
    config, errors = validate_native_config(offline_env())
    assert errors == []
    assert config == {"apiBaseUrl": "", "offlineMode": True, "backendStatus": "not_configured"}


def test_offline_shell_rejects_accidental_api_url():
    env = {**offline_env(), "FX_NATIVE_API_BASE_URL": "https://example.test"}
    config, errors = validate_native_config(env)
    assert config is None
    assert any("نباید" in item for item in errors)


def test_offline_shell_bundle_generation_and_audit(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "index.html").write_text(
        '<!doctype html><html><script src="/static/runtime-config.js"></script>'
        '<script src="/static/api-base.js"></script></html>', encoding="utf-8")
    (source / "api-base.js").write_text("// api resolver", encoding="utf-8")
    output = tmp_path / "build/native/runtime-config.js"
    result = generate(output, offline_env(), source_dir=source)
    assert result["written"] is True
    capacitor = json.loads((output.parent / "capacitor.config.json").read_text())
    assert capacitor["appId"] == "app.forex.signal.analyst"
    audit = audit_bundle(output.parent / "www", output.parent / "manifest.json")
    assert audit["ok"] is True


def test_offline_shell_audit_rejects_hidden_backend_origin(tmp_path):
    web = tmp_path / "www"
    (web / "static").mkdir(parents=True)
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    (web / "static/runtime-config.js").write_text(
        'root.FX_RUNTIME_CONFIG={"apiBaseUrl":"https://wrong.test",'
        '"offlineMode":true,"backendStatus":"not_configured"};', encoding="utf-8")
    result = audit_bundle(web)
    assert result["ok"] is False
    assert any("Offline" in item for item in result["errors"])



def test_native_bundle_audit_rejects_hardcoded_password_but_allows_dynamic_form_value(tmp_path):
    web = tmp_path / "www"
    (web / "static").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><script>const payload={new_password:newPassword};</script></html>',
        encoding="utf-8")
    (web / "static/runtime-config.js").write_text(
        'root.FX_RUNTIME_CONFIG={"apiBaseUrl":"","offlineMode":true,"backendStatus":"not_configured"};',
        encoding="utf-8")
    assert audit_bundle(web)["ok"] is True

    (web / "index.html").write_text(
        '<html><script>const password="embedded-secret-value";</script></html>',
        encoding="utf-8")
    result = audit_bundle(web)
    assert result["ok"] is False
    assert any("credential/secret" in item for item in result["errors"])
