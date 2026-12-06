from __future__ import annotations
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_module():
    spec = importlib.util.spec_from_file_location("cloud_external_preflight", ROOT / "scripts/cloud_external_preflight.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_external_preflight_passes_only_with_dns_tls_auth_boundary_and_hsts(monkeypatch):
    module = load_module()
    monkeypatch.setattr(module.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, ("203.0.113.10", 0))])
    class Sock:
        def __enter__(self): return self
        def __exit__(self, *args): return False
    monkeypatch.setattr(module.socket, "create_connection", lambda *a, **k: Sock())
    class Headers(dict):
        def get(self, key, default=""): return super().get(key, default)
    class Response:
        status = 200
        headers = Headers({"Strict-Transport-Security": "max-age=31536000"})
        def __enter__(self): return self
        def __exit__(self, *args): return False
    import urllib.error
    def fake_open(*args, **kwargs):
        raise urllib.error.HTTPError("https://fx.example.com/api/health", 401, "Unauthorized", Headers({"Strict-Transport-Security": "max-age=31536000"}), None)
    monkeypatch.setattr(module.urllib.request, "urlopen", fake_open)
    result = module.run("fx.example.com", "203.0.113.10")
    assert result["status"] == "EXTERNAL_PREFLIGHT_PASS"
    assert result["checks"]["public_tls_valid"] is True
    assert result["checks"]["anonymous_private_api_rejected"] is True
    assert result["deployment_allowed"] is False and result["orders_sent"] == 0


def test_external_preflight_blocks_dns_mismatch_and_never_uses_credentials(monkeypatch):
    module = load_module()
    monkeypatch.setattr(module.socket, "getaddrinfo", lambda *a, **k: [(None, None, None, None, ("203.0.113.11", 0))])
    monkeypatch.setattr(module.socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(OSError("closed")))
    result = module.run("fx.example.com", "203.0.113.10")
    assert result["status"] == "BLOCKED"
    assert "dns_matches_expected_ip" in result["blockers"]
    assert result["credentials_used"] is False
    assert result["secrets_values_exposed"] is False


def test_ubuntu_provision_script_is_guarded_and_does_not_publish_app_port():
    script = (ROOT / "scripts/provision_ubuntu_cloud_host.sh").read_text()
    assert 'VERSION_ID:-}" != "24.04"' in script
    assert "docker-compose-v2" in script
    assert "ufw deny 8765/tcp" in script
    assert "ufw allow 443/tcp" in script
    assert "ufw allow 80/tcp" in script
