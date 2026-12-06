import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from staging_acceptance import run_acceptance


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = json.dumps(body).encode()
    def read(self, limit):
        return self._body[:limit]
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False


class FakeOpener:
    def __init__(self):
        self.revoked = False
    def open(self, request, timeout):
        path = request.full_url.split(".test", 1)[-1]
        token = request.get_header("Authorization")
        if path == "/api/health":
            return FakeResponse(401, {"detail": "auth required"})
        if path == "/api/auth/login":
            return FakeResponse(200, {"access_token": "test-bearer", "token_type": "Bearer"})
        if path == "/api/auth/me":
            return FakeResponse(401 if self.revoked else 200,
                                {"authenticated": not self.revoked, "username": "operator"})
        if path == "/api/providers/status":
            return FakeResponse(200, {"providers": {
                "prices": {"state": "missing_configuration", "api_key_exposed": False},
                "dxy": {"state": "missing_configuration", "api_key_exposed": False},
                "news": {"state": "missing_configuration", "api_key_exposed": False},
            }})
        if path == "/api/release/readiness":
            return FakeResponse(200, {"release_ready": False, "deployment_allowed": False,
                "execution_enabled": False, "orders_sent": 0,
                "checks": [{"id": "providers", "state": "BLOCKED"}]})
        if path == "/api/auth/logout":
            self.revoked = True
            return FakeResponse(200, {"revoked": True})
        raise AssertionError(path)


def test_staging_acceptance_exercises_secure_login_provider_and_logout_flow():
    result = run_acceptance(FakeOpener(), "https://fx-staging.test", "operator", "not-a-real-secret")
    assert result.secure_flow_passed is True
    assert result.release_ready is False
    assert result.provider_states == {
        "tiingo": "missing_configuration", "dxy": "missing_configuration",
        "news": "missing_configuration"}
    assert result.blockers == ["providers"]


def test_staging_acceptance_refuses_plain_http():
    import pytest
    with pytest.raises(ValueError):
        run_acceptance(FakeOpener(), "http://fx-staging.test", "operator", "password")


def test_production_https_asgi_acceptance_path(monkeypatch, tmp_path):
    sys.path.insert(0, str(ROOT / "app"))
    import api_server
    from fastapi.testclient import TestClient

    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "fx-staging.test")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "https://fx-staging.test")
    monkeypatch.setenv("FX_AUTH_SECRET", "z" * 48)
    monkeypatch.setenv("FX_ADMIN_USERNAME", "operator")
    monkeypatch.setenv("FX_ADMIN_PASSWORD", "a-test-password-long-enough")
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "staging.sqlite3"))
    client = TestClient(api_server.app, base_url="https://fx-staging.test")

    assert client.get("/api/health").status_code == 401
    login = client.post("/api/auth/login", json={
        "username": "operator", "password": "a-test-password-long-enough"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    provider = client.get("/api/providers/status", headers=headers)
    assert provider.status_code == 200
    assert provider.json()["credentials_exposed"] is False
    release = client.get("/api/release/readiness", headers=headers)
    assert release.status_code == 200
    assert release.json()["deployment_allowed"] is False
    assert release.json()["execution_enabled"] is False
    assert release.json()["orders_sent"] == 0

    logout = client.post("/api/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401



class LoginWithoutTokenOpener(FakeOpener):
    def open(self, request, timeout):
        path = request.full_url.split(".test", 1)[-1]
        if path == "/api/health":
            return FakeResponse(401, {})
        if path == "/api/auth/login":
            return FakeResponse(200, {"token_type": "Bearer"})
        raise AssertionError(path)


def test_staging_acceptance_stops_when_login_has_no_bearer():
    result = run_acceptance(LoginWithoutTokenOpener(), "https://fx-staging.test", "operator", "secret")
    assert result.secure_flow_passed is False
    assert result.checks["login_issues_bearer"] is False
    assert result.provider_states == {}


class IdentityMismatchOpener(FakeOpener):
    def open(self, request, timeout):
        path = request.full_url.split(".test", 1)[-1]
        if path == "/api/auth/me":
            return FakeResponse(200, {"authenticated": True, "username": "someone-else"})
        return super().open(request, timeout)


def test_staging_acceptance_detects_identity_mismatch():
    result = run_acceptance(IdentityMismatchOpener(), "https://fx-staging.test", "operator", "secret")
    assert result.checks["identity_matches_operator"] is False
    assert result.secure_flow_passed is False


class SecretEchoOpener(FakeOpener):
    def open(self, request, timeout):
        path = request.full_url.split(".test", 1)[-1]
        if path == "/api/providers/status":
            return FakeResponse(200, {"providers": {"prices": {
                "state": "configured", "api_key": "must-not-be-returned"}}})
        return super().open(request, timeout)


def test_staging_acceptance_fails_if_provider_api_key_is_echoed():
    result = run_acceptance(SecretEchoOpener(), "https://fx-staging.test", "operator", "secret")
    assert result.checks["provider_status_private_and_secret_safe"] is False
    assert result.secure_flow_passed is False
