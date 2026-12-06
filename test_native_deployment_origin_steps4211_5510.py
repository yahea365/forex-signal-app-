from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))

from deployment_readiness import deployment_preflight  # noqa: E402


def _base_env(monkeypatch):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_PUBLIC_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("FX_AUTH_SECRET", "x" * 40)
    monkeypatch.setenv("FX_ADMIN_PASSWORD", "a-strong-password-123")
    monkeypatch.setenv("FX_ADMIN_USERNAME", "operator")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "api.example.test")
    monkeypatch.setenv("FX_TRUST_PROXY_TLS", "true")
    monkeypatch.setenv("FX_APP_DB_PATH", "/var/lib/fx/app.sqlite3")


def test_capacitor_local_origin_is_accepted_for_native_webview(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "capacitor://localhost")
    report = deployment_preflight()
    assert report["checks"]["allowed_origins_configured"] is True


def test_https_web_origin_and_capacitor_origin_can_coexist(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "https://app.example.test,capacitor://localhost")
    report = deployment_preflight()
    assert report["checks"]["allowed_origins_configured"] is True


def test_rejects_non_https_web_origins_and_origin_paths(monkeypatch):
    _base_env(monkeypatch)
    for value in ("http://app.example.test", "https://app.example.test/path", "https://u:p@app.example.test"):
        monkeypatch.setenv("FX_ALLOWED_ORIGINS", value)
        assert deployment_preflight()["checks"]["allowed_origins_configured"] is False


def test_invalid_port_is_rejected(monkeypatch):
    _base_env(monkeypatch)
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "https://app.example.test:bad")
    assert deployment_preflight()["checks"]["allowed_origins_configured"] is False
