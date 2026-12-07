"""End-to-end tests for persistent Elia Trade user accounts and role controls."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from fastapi.testclient import TestClient
import api_server


def setup_env(monkeypatch, tmp_path):
    monkeypatch.setenv("FX_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("FX_PUBLIC_BASE_URL", "https://app.example.test")
    monkeypatch.setenv("FX_ALLOWED_HOSTS", "app.example.test")
    monkeypatch.setenv("FX_ALLOWED_ORIGINS", "https://app.example.test")
    monkeypatch.setenv("FX_TRUST_PROXY_TLS", "true")
    monkeypatch.setenv("FX_AUTH_SECRET", "test-secret-value-that-is-at-least-32-bytes")
    monkeypatch.setenv("FX_ADMIN_USERNAME", "owner")
    monkeypatch.setenv("FX_ADMIN_PASSWORD", "owner-initial-password-123")
    monkeypatch.setenv("FX_APP_DB_PATH", str(tmp_path / "accounts.sqlite3"))
    monkeypatch.setenv("FX_THROTTLE_DB_PATH", str(tmp_path / "throttle.sqlite3"))
    api_server._login_attempts.clear()
    return TestClient(api_server.app, base_url="https://app.example.test")


def h(token=None):
    value = {"origin": "https://app.example.test", "x-forwarded-proto": "https"}
    if token:
        value["authorization"] = "Bearer " + token
    return value


def test_signup_login_password_change_and_relogin(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    created = client.post("/api/auth/register", headers=h(), json={
        "username": "trader_one", "password": "a-secure-user-password-456"})
    assert created.status_code == 200
    assert created.json()["role"] == "user"

    admin = client.post("/api/auth/login", headers=h(), json={
        "username": "owner", "password": "owner-initial-password-123"})
    assert admin.status_code == 200
    admin_token = admin.json()["access_token"]
    assert client.get("/api/auth/me", headers=h(admin_token)).json()["role"] == "admin"

    user = client.post("/api/auth/login", headers=h(), json={
        "username": "trader_one", "password": "a-secure-user-password-456"})
    assert user.status_code == 200
    user_token = user.json()["access_token"]
    assert client.get("/api/auth/me", headers=h(user_token)).json()["role"] == "user"

    denied = client.get("/api/admin/users", headers=h(user_token))
    assert denied.status_code == 403

    changed = client.post("/api/auth/change-password", headers=h(user_token), json={
        "current_password": "a-secure-user-password-456",
        "new_password": "a-different-secure-password-789"})
    assert changed.status_code == 200
    assert changed.json()["sessions_revoked"] is True
    assert client.get("/api/auth/me", headers=h(user_token)).status_code == 401

    old_login = client.post("/api/auth/login", headers=h(), json={
        "username": "trader_one", "password": "a-secure-user-password-456"})
    assert old_login.status_code == 401
    new_login = client.post("/api/auth/login", headers=h(), json={
        "username": "trader_one", "password": "a-different-secure-password-789"})
    assert new_login.status_code == 200


def test_admin_can_list_disable_and_delete_user(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    client.post("/api/auth/register", headers=h(), json={
        "username": "trader_two", "password": "another-secure-password-456"})
    admin = client.post("/api/auth/login", headers=h(), json={
        "username": "owner", "password": "owner-initial-password-123"})
    token = admin.json()["access_token"]

    users = client.get("/api/admin/users", headers=h(token))
    assert users.status_code == 200
    assert {u["username"] for u in users.json()["users"]} == {"owner", "trader_two"}

    disabled = client.patch("/api/admin/users/trader_two/enabled", headers=h(token), json={"enabled": False})
    assert disabled.status_code == 200
    denied_login = client.post("/api/auth/login", headers=h(), json={
        "username": "trader_two", "password": "another-secure-password-456"})
    assert denied_login.status_code == 401

    enabled = client.patch("/api/admin/users/trader_two/enabled", headers=h(token), json={"enabled": True})
    assert enabled.status_code == 200
    deleted = client.delete("/api/admin/users/trader_two", headers=h(token))
    assert deleted.status_code == 200
    assert client.get("/api/admin/users", headers=h(token)).json()["users"][0]["username"] == "owner"


def test_registration_cannot_create_admin_and_rejects_weak_password(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    weak = client.post("/api/auth/register", headers=h(), json={
        "username": "weak_user", "password": "short"})
    assert weak.status_code == 422
    created = client.post("/api/auth/register", headers=h(), json={
        "username": "ordinary", "password": "ordinary-secure-password-456"})
    assert created.status_code == 200
    assert created.json()["role"] == "user"
    assert "role" not in created.request.content.decode("utf-8")


def test_admin_cannot_delete_self_or_last_admin(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    admin = client.post("/api/auth/login", headers=h(), json={
        "username": "owner", "password": "owner-initial-password-123"})
    token = admin.json()["access_token"]
    assert client.delete("/api/admin/users/owner", headers=h(token)).status_code == 400



def test_signup_cannot_claim_bootstrap_admin_name(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    response = client.post("/api/auth/register", headers=h(), json={
        "username": "owner", "password": "some-secure-password-456"})
    assert response.status_code == 409


def test_last_active_admin_cannot_be_disabled(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    admin = client.post("/api/auth/login", headers=h(), json={
        "username": "owner", "password": "owner-initial-password-123"})
    token = admin.json()["access_token"]
    response = client.patch("/api/admin/users/owner/enabled", headers=h(token), json={"enabled": False})
    assert response.status_code == 404
    assert client.get("/api/admin/users", headers=h(token)).status_code == 200



def test_user_can_change_username_after_password_confirmation(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    client.post("/api/auth/register", headers=h(), json={
        "username": "rename_me", "password": "rename-secure-password-456"})
    login = client.post("/api/auth/login", headers=h(), json={
        "username": "rename_me", "password": "rename-secure-password-456"})
    token = login.json()["access_token"]
    changed = client.post("/api/auth/change-username", headers=h(token), json={
        "current_password": "rename-secure-password-456", "new_username": "renamed_user"})
    assert changed.status_code == 200
    assert changed.json()["username"] == "renamed_user"
    assert client.get("/api/auth/me", headers=h(token)).status_code == 401
    assert client.post("/api/auth/login", headers=h(), json={
        "username": "rename_me", "password": "rename-secure-password-456"}).status_code == 401
    assert client.post("/api/auth/login", headers=h(), json={
        "username": "renamed_user", "password": "rename-secure-password-456"}).status_code == 200



def test_persisted_admin_can_login_without_bootstrap_password_env(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    seeded = client.post("/api/auth/login", headers=h(), json={
        "username": "owner", "password": "owner-initial-password-123"})
    assert seeded.status_code == 200
    monkeypatch.delenv("FX_ADMIN_USERNAME")
    monkeypatch.delenv("FX_ADMIN_PASSWORD")
    relogin = client.post("/api/auth/login", headers=h(), json={
        "username": "owner", "password": "owner-initial-password-123"})
    assert relogin.status_code == 200



def test_admin_can_reset_user_password_and_revoke_old_sessions(monkeypatch, tmp_path):
    client = setup_env(monkeypatch, tmp_path)
    client.post("/api/auth/register", headers=h(), json={
        "username": "reset_user", "password": "old-secure-password-456"})
    user_login = client.post("/api/auth/login", headers=h(), json={
        "username": "reset_user", "password": "old-secure-password-456"})
    old_token = user_login.json()["access_token"]
    admin = client.post("/api/auth/login", headers=h(), json={
        "username": "owner", "password": "owner-initial-password-123"})
    admin_token = admin.json()["access_token"]
    reset = client.put("/api/admin/users/reset_user/password", headers=h(admin_token), json={
        "new_password": "admin-reset-password-789"})
    assert reset.status_code == 200
    assert client.get("/api/auth/me", headers=h(old_token)).status_code == 401
    assert client.post("/api/auth/login", headers=h(), json={
        "username": "reset_user", "password": "old-secure-password-456"}).status_code == 401
    assert client.post("/api/auth/login", headers=h(), json={
        "username": "reset_user", "password": "admin-reset-password-789"}).status_code == 200
