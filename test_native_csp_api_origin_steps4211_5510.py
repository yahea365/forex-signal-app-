"""Regression tests for the native-shell HTTPS API origin and CSP boundary."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))

from api_server import _csp_connect_sources  # noqa: E402


def test_csp_allows_only_bare_https_origins():
    value = _csp_connect_sources({
        "FX_ALLOWED_ORIGINS": (
            "https://api.example.test, https://app.example.test/, "
            "http://insecure.example, https://evil.example/path, "
            "https://user:pass@bad.example, javascript:alert(1)"
        )
    })
    assert value == "https://api.example.test https://app.example.test"


def test_csp_deduplicates_and_normalizes_origins():
    value = _csp_connect_sources({
        "FX_ALLOWED_ORIGINS": "https://API.EXAMPLE.test,https://api.example.test/"
    })
    assert value == "https://api.example.test"


def test_csp_ignores_malformed_ports_and_ipv6_authority_errors():
    value = _csp_connect_sources({
        "FX_ALLOWED_ORIGINS": "https://api.example.test:bad,https://[broken"
    })
    assert value == ""


def test_response_csp_includes_approved_api_origin(monkeypatch):
    from fastapi.testclient import TestClient
    import api_server

    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "https://api.example.test")
    response = TestClient(api_server.app).get("/")
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert "connect-src 'self' https://api.example.test" in csp
    assert "object-src 'none'" in csp


def test_response_csp_does_not_reflect_untrusted_origin(monkeypatch):
    from fastapi.testclient import TestClient
    import api_server

    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "local")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "https://good.example.test,https://bad.example.test/path")
    response = TestClient(api_server.app).get("/")
    csp = response.headers["content-security-policy"]
    assert "https://good.example.test" in csp
    assert "bad.example.test" not in csp
