from __future__ import annotations
import json
from pathlib import Path

from scripts.prepare_android_native_project import prepare
from scripts.run_android_debug_build import build
from scripts.audit_native_bundle import audit_bundle


def offline_env():
    return {
        "FX_NATIVE_OFFLINE_SHELL": "true",
        "FX_ANDROID_APP_ID": "app.forex.signal.analyst",
        "FX_ANDROID_APP_NAME": "تحلیلگر هوشمند فارکس",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    }


def seed_static(root: Path):
    static = root / "app" / "static"
    static.mkdir(parents=True)
    (static / "index.html").write_text(
        '<!doctype html><html><script src="/static/runtime-config.js"></script>'
        '<script src="/static/api-base.js"></script></html>', encoding="utf-8")
    (static / "api-base.js").write_text("// api resolver", encoding="utf-8")


def test_offline_native_prepare_builds_and_audits_bundle_before_capacitor_block(tmp_path):
    seed_static(tmp_path)
    result = prepare(root=tmp_path, env=offline_env(), add_android=True)
    assert result["status"] == "BLOCKED"
    assert result["network_installers_invoked"] is False
    assert (tmp_path / "build/native/www/index.html").is_file()
    runtime = (tmp_path / "build/native/www/static/runtime-config.js").read_text()
    assert '"apiBaseUrl": ""' in runtime
    assert '"offlineMode": true' in runtime
    audit = audit_bundle(tmp_path / "build/native/www")
    assert audit["ok"] is True
    assert any("Capacitor CLI محلی نصب نیست" in item for item in result["blockers"])


def test_offline_debug_build_generates_bundle_then_fails_closed_without_capacitor(tmp_path):
    seed_static(tmp_path)
    result = build(root=tmp_path, env=offline_env(), execute=True)
    assert result["status"] == "BLOCKED"
    assert result["network_installers_invoked"] is False
    assert (tmp_path / "build/native/www/index.html").is_file()
    assert any("Capacitor CLI محلی نصب نیست" in item for item in result["blockers"])


def test_offline_build_rejects_accidental_backend_origin(tmp_path):
    seed_static(tmp_path)
    env = {**offline_env(), "FX_NATIVE_API_BASE_URL": "https://unexpected.invalid"}
    result = build(root=tmp_path, env=env, execute=True)
    assert result["status"] == "BLOCKED"
    assert any("باید در Offline Shell خالی باشد" in item for item in result["blockers"])
    assert not (tmp_path / "build/native/www").exists()


def test_native_webview_skips_pwa_service_worker_and_browser_install_ui():
    html = (Path(__file__).resolve().parents[1] / "app/static/index.html").read_text(encoding="utf-8")
    assert "const nativeShell=location.protocol==='capacitor:'||location.protocol==='ionic:'||location.protocol==='file:'" in html
    assert "if(!nativeShell&&'serviceWorker'in navigator)" in html
    assert "$('pwaTools').style.display='none'" in html
    assert "اعلان Push هنوز راه‌اندازی نشده است" in html
    assert "testNativeNotification" in html
