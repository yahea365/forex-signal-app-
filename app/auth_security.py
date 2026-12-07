"""Small, dependency-free bearer authentication for the single-owner staging app.

Production use requires a high-entropy server-side FX_AUTH_SECRET and an
operator-provisioned FX_ADMIN_USERNAME / FX_ADMIN_PASSWORD. No public signup.
"""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, time, sqlite3
from typing import Any
from auth_session_store import create_session, session_is_active, revoke_session
from account_store import ensure_bootstrap_admin, verify_user_password, get_user, revoke_user_sessions, has_active_admin

TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def auth_configured() -> bool:
    if len(os.environ.get("FX_AUTH_SECRET", "")) < 32:
        return False
    bootstrap_ready = (len(os.environ.get("FX_ADMIN_USERNAME", "").strip()) >= 3
                       and len(os.environ.get("FX_ADMIN_PASSWORD", "")) >= 14)
    try:
        return bootstrap_ready or has_active_admin()
    except (OSError, sqlite3.Error):
        return False


def authenticate_password(username: str, password: str) -> bool:
    if not auth_configured() or not username or not password:
        return False
    ensure_bootstrap_admin(os.environ.get("FX_ADMIN_USERNAME", ""), os.environ.get("FX_ADMIN_PASSWORD", ""))
    return verify_user_password(username, password) is not None


def issue_token(username: str, now: int | None = None) -> dict[str, Any]:
    secret = os.environ.get("FX_AUTH_SECRET", "").encode()
    if len(secret) < 32:
        raise ValueError("FX_AUTH_SECRET must contain at least 32 characters")
    ensure_bootstrap_admin(os.environ.get("FX_ADMIN_USERNAME", ""), os.environ.get("FX_ADMIN_PASSWORD", ""))
    user = get_user(username)
    if not user or not user["enabled"]:
        raise ValueError("Account is not active")
    issued = int(time.time() if now is None else now)
    payload = {"sub": user["username"], "role": user["role"], "iat": issued, "exp": issued + TOKEN_TTL_SECONDS,
               "jti": secrets.token_urlsafe(12), "scope": "app"}
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
    # Persist the jti before returning a token; storage failures fail closed.
    create_session(payload["jti"], username, payload["exp"], issued)
    return {"access_token": body + "." + signature, "token_type": "Bearer",
            "expires_in": TOKEN_TTL_SECONDS, "username": username}


def verify_token(token: str, now: int | None = None) -> dict[str, Any] | None:
    try:
        body, signature = token.split(".", 1)
        secret = os.environ.get("FX_AUTH_SECRET", "").encode()
        if len(secret) < 32:
            return None
        expected = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(_unb64(body))
        current = int(time.time() if now is None else now)
        if (not isinstance(payload, dict) or not payload.get("sub")
                or payload.get("scope") != "app" or int(payload.get("exp", 0)) <= current
                or int(payload.get("iat", current + 1)) > current + 30
                or not payload.get("jti")):
            return None
        user = get_user(str(payload["sub"]))
        if not user or not user["enabled"] or user["role"] != payload.get("role"):
            return None
        if not session_is_active(str(payload["jti"]), str(payload["sub"]), int(payload["exp"]), current):
            return None
        return payload
    except (ValueError, TypeError, KeyError, OverflowError, json.JSONDecodeError, UnicodeDecodeError, OSError, sqlite3.Error):
        return None


def revoke_token(token: str) -> bool:
    """Revoke one previously issued token; unknown/malformed tokens fail safely."""
    claims = verify_token(token)
    if not claims:
        return False
    return revoke_session(str(claims["jti"]))
