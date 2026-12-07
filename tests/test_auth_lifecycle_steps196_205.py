"""Product-focused acceptance tests for the complete single-owner auth lifecycle."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from fastapi.testclient import TestClient
import api_server
from auth_security import issue_token, verify_token, TOKEN_TTL_SECONDS
from auth_session_store import _connect

client = TestClient(api_server.app)


def configure(monkeypatch, db_path):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_PUBLIC_BASE_URL", "https://app.example.test")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "app.example.test")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "https://app.example.test")
    monkeypatch.setenv("FX_TRUST_PROXY_TLS", "true")
    monkeypatch.setenv("FX_AUTH_SECRET", "x" * 48)
    monkeypatch.setenv("FX_ADMIN_USERNAME", "operator")
    monkeypatch.setenv("FX_ADMIN_PASSWORD", "a-long-test-password-123")
    monkeypatch.setenv("FX_APP_DB_PATH", str(db_path))
    api_server._login_attempts.clear()


def headers(token=None):
    result = {"host": "app.example.test", "x-forwarded-proto": "https",
              "origin": "https://app.example.test"}
    if token:
        result["authorization"] = "Bearer " + token
    return result


def login():
    return client.post("/api/auth/login", headers=headers(), json={
        "username": "operator", "password": "a-long-test-password-123"})


def test_full_login_identity_logout_and_relogin_cycle(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path / "app.sqlite3")
    first = login()
    assert first.status_code == 200
    token = first.json()["access_token"]
    assert client.get("/api/auth/me", headers=headers(token)).json() == {
        "authenticated": True, "username": "operator", "role": "admin"}
    assert client.post("/api/auth/logout", headers=headers(token)).json()["revoked"] is True
    assert client.get("/api/auth/me", headers=headers(token)).status_code == 401
    second = login()
    assert second.status_code == 200
    assert client.get("/api/auth/me", headers=headers(second.json()["access_token"])).status_code == 200


def test_session_database_failure_fails_closed_at_login(monkeypatch, tmp_path):
    # A directory cannot be opened as a SQLite database file.
    configure(monkeypatch, tmp_path)
    response = login()
    assert response.status_code == 503
    assert "access_token" not in response.json()


def test_database_failure_does_not_validate_previously_signed_token(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path / "valid.sqlite3")
    token = issue_token("operator")["access_token"]
    assert verify_token(token) is not None
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path))
    assert verify_token(token) is None


def test_session_cap_is_transactionally_enforced_for_simultaneous_logins(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path / "concurrent.sqlite3")
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: login(), range(8)))
    assert all(r.status_code == 200 for r in responses)
    tokens = [r.json()["access_token"] for r in responses]
    valid = [token for token in tokens if verify_token(token) is not None]
    assert len(valid) == 5


def test_logout_endpoint_rejects_replayed_revocation(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path / "replay.sqlite3")
    token = login().json()["access_token"]
    assert client.post("/api/auth/logout", headers=headers(token)).status_code == 200
    assert client.post("/api/auth/logout", headers=headers(token)).status_code == 401


def test_expired_session_row_is_not_resurrected_by_valid_signature(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path / "expired.sqlite3")
    token = issue_token("operator", now=100)["access_token"]
    assert verify_token(token, now=100 + TOKEN_TTL_SECONDS) is None


def test_session_database_contains_no_bearer_token_or_password(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path / "secrets.sqlite3")
    token = login().json()["access_token"]
    with _connect() as con:
        rows = con.execute("SELECT jti, username, expires_at, created_at FROM auth_sessions").fetchall()
    assert len(rows) == 1
    assert token not in str(rows)
    assert "a-long-test-password-123" not in str(rows)


def test_ui_logout_copy_does_not_claim_unconfirmed_server_revocation():
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "خروج از حساب" in html
    assert "serverRevoked?" in html
    assert "ابطال نشست در سرور تأیید نشد" in html
    assert "نشست در سرور نیز باطل شد" in html
