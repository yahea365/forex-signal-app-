"""Persistent user accounts for Elia Trade.

Passwords are stored as PBKDF2-HMAC-SHA256 hashes; plaintext passwords and
bearer tokens are never persisted. SQLite is intended for one Railway replica
with a persistent volume.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from pathlib import Path
from typing import Any

_ITERATIONS = 310_000
_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "fx_app_history.sqlite3"


def _connect() -> sqlite3.Connection:
    path = Path(os.environ.get("FX_APP_DB_PATH", str(_DEFAULT_DB))).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=10000")
    return con


def _initialize(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS app_users (
        username TEXT PRIMARY KEY COLLATE NOCASE,
        password_salt BLOB NOT NULL,
        password_hash BLOB NOT NULL,
        password_iterations INTEGER NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','user')),
        enabled INTEGER NOT NULL DEFAULT 1,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_app_users_role_enabled ON app_users(role, enabled)")
    # The bootstrap rotation path revokes old bearer sessions. Initialize the
    # session table here as well, so first-time admin recovery works even before
    # the first token has ever been issued.
    con.execute("""CREATE TABLE IF NOT EXISTS auth_sessions (
        jti TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at INTEGER NOT NULL,
        created_at INTEGER NOT NULL, revoked_at INTEGER
    )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(username, created_at)")


def _password_hash(password: str, salt: bytes, iterations: int = _ITERATIONS) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=32)


def validate_username(username: str) -> str:
    value = username.strip()
    if not 3 <= len(value) <= 32 or not all(c.isalnum() or c in "._-" for c in value):
        raise ValueError("نام کاربری باید ۳ تا ۳۲ نویسه و فقط شامل حروف، عدد، نقطه، خط تیره یا زیرخط باشد.")
    return value


def validate_password(password: str) -> None:
    if len(password) < 12 or len(password) > 128:
        raise ValueError("گذرواژه باید دست‌کم ۱۲ و حداکثر ۱۲۸ نویسه باشد.")


def create_user(username: str, password: str, role: str = "user", now: int | None = None) -> dict[str, Any]:
    username = validate_username(username)
    validate_password(password)
    if role not in {"admin", "user"}:
        raise ValueError("نقش حساب نامعتبر است.")
    import time
    stamp = int(time.time() if now is None else now)
    salt = secrets.token_bytes(16)
    digest = _password_hash(password, salt)
    with _connect() as con:
        _initialize(con)
        con.execute("BEGIN IMMEDIATE")
        con.execute(
            "INSERT INTO app_users(username,password_salt,password_hash,password_iterations,role,enabled,created_at,updated_at) VALUES(?,?,?,?,?,1,?,?)",
            (username, salt, digest, _ITERATIONS, role, stamp, stamp),
        )
    return get_user(username)


def ensure_bootstrap_admin(username: str, password: str) -> None:
    """Create the initial admin once; optionally apply a one-time operator rotation.

    FX_ADMIN_PASSWORD_ROTATION_ID is an operator-controlled, non-secret version
    marker. A changed marker applies the configured password once and is stored
    in the same durable database transaction. Later user password changes are
    not overwritten on ordinary restarts.
    """
    if not username or not password or len(password) < 14:
        return
    try:
        normalized = validate_username(username)
        validate_password(password)
    except ValueError:
        return
    rotation_id = os.environ.get("FX_ADMIN_PASSWORD_ROTATION_ID", "").strip()
    with _connect() as con:
        _initialize(con)
        con.execute("""CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""")
        con.execute("BEGIN IMMEDIATE")
        exists = con.execute(
            "SELECT username FROM app_users WHERE username=? COLLATE NOCASE",
            (normalized,),
        ).fetchone()
        if rotation_id:
            marker_key = "admin_password_rotation:" + normalized.casefold()
            marker = con.execute("SELECT value FROM app_meta WHERE key=?", (marker_key,)).fetchone()
            if not marker or marker["value"] != rotation_id:
                salt = secrets.token_bytes(16)
                digest = _password_hash(password, salt)
                import time
                stamp = int(time.time())
                if exists:
                    con.execute(
                        "UPDATE app_users SET password_salt=?,password_hash=?,password_iterations=?,role='admin',enabled=1,updated_at=? WHERE username=? COLLATE NOCASE",
                        (salt, digest, _ITERATIONS, stamp, normalized),
                    )
                else:
                    admin_exists = con.execute(
                        "SELECT 1 FROM app_users WHERE role='admin' AND enabled=1 LIMIT 1"
                    ).fetchone()
                    if admin_exists:
                        return
                    con.execute(
                        "INSERT INTO app_users(username,password_salt,password_hash,password_iterations,role,enabled,created_at,updated_at) VALUES(?,?,?,?, 'admin',1,?,?)",
                        (normalized, salt, digest, _ITERATIONS, stamp, stamp),
                    )
                con.execute(
                    "INSERT INTO app_meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (marker_key, rotation_id),
                )
                con.execute(
                    "UPDATE auth_sessions SET revoked_at=unixepoch() WHERE username=? COLLATE NOCASE AND revoked_at IS NULL",
                    (normalized,),
                )
                return
        if exists:
            return
        admin_exists = con.execute("SELECT 1 FROM app_users WHERE role='admin' AND enabled=1 LIMIT 1").fetchone()
        if admin_exists:
            return
        salt = secrets.token_bytes(16)
        digest = _password_hash(password, salt)
        import time
        stamp = int(time.time())
        con.execute(
            "INSERT INTO app_users(username,password_salt,password_hash,password_iterations,role,enabled,created_at,updated_at) VALUES(?,?,?,?, 'admin',1,?,?)",
            (normalized, salt, digest, _ITERATIONS, stamp, stamp),
        )

def has_active_admin() -> bool:
    with _connect() as con:
        _initialize(con)
        row = con.execute("SELECT 1 FROM app_users WHERE role='admin' AND enabled=1 LIMIT 1").fetchone()
    return row is not None


def get_user(username: str) -> dict[str, Any] | None:
    with _connect() as con:
        _initialize(con)
        row = con.execute("SELECT username,role,enabled,created_at,updated_at FROM app_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    return dict(row) if row else None


def verify_user_password(username: str, password: str) -> dict[str, Any] | None:
    with _connect() as con:
        _initialize(con)
        row = con.execute("SELECT * FROM app_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not row or not row["enabled"]:
        return None
    candidate = _password_hash(password, bytes(row["password_salt"]), int(row["password_iterations"]))
    if not hmac.compare_digest(candidate, bytes(row["password_hash"])):
        return None
    return {"username": row["username"], "role": row["role"]}


def change_password(username: str, current_password: str, new_password: str) -> bool:
    validate_password(new_password)
    with _connect() as con:
        _initialize(con)
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM app_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
        if not row or not row["enabled"]:
            return False
        candidate = _password_hash(current_password, bytes(row["password_salt"]), int(row["password_iterations"]))
        if not hmac.compare_digest(candidate, bytes(row["password_hash"])):
            return False
        salt = secrets.token_bytes(16)
        digest = _password_hash(new_password, salt)
        import time
        con.execute("UPDATE app_users SET password_salt=?,password_hash=?,password_iterations=?,updated_at=? WHERE username=?",
                    (salt, digest, _ITERATIONS, int(time.time()), row["username"]))
    return True


def change_username(username: str, current_password: str, new_username: str) -> str | None:
    new_username = validate_username(new_username)
    with _connect() as con:
        _initialize(con)
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM app_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
        if not row or not row["enabled"]:
            return None
        candidate = _password_hash(current_password, bytes(row["password_salt"]), int(row["password_iterations"]))
        if not hmac.compare_digest(candidate, bytes(row["password_hash"])):
            return None
        con.execute("UPDATE app_users SET username=?,updated_at=unixepoch() WHERE username=?",
                    (new_username, row["username"]))
        con.execute("UPDATE auth_sessions SET revoked_at=unixepoch() WHERE username=? COLLATE NOCASE AND revoked_at IS NULL",
                    (row["username"],))
    return new_username


def admin_reset_password(username: str, new_password: str) -> bool:
    validate_password(new_password)
    with _connect() as con:
        _initialize(con)
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT username FROM app_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
        if not row:
            return False
        salt = secrets.token_bytes(16)
        digest = _password_hash(new_password, salt)
        import time
        con.execute("UPDATE app_users SET password_salt=?,password_hash=?,password_iterations=?,updated_at=? WHERE username=? COLLATE NOCASE",
                    (salt, digest, _ITERATIONS, int(time.time()), row["username"]))
        con.execute("UPDATE auth_sessions SET revoked_at=unixepoch() WHERE username=? COLLATE NOCASE AND revoked_at IS NULL",
                    (row["username"],))
    return True


def list_users() -> list[dict[str, Any]]:
    with _connect() as con:
        _initialize(con)
        rows = con.execute("SELECT username,role,enabled,created_at,updated_at FROM app_users ORDER BY created_at,username").fetchall()
    return [dict(row) for row in rows]


def set_user_enabled(username: str, enabled: bool) -> bool:
    with _connect() as con:
        _initialize(con)
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT username,role,enabled FROM app_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
        if not row:
            return False
        if not enabled and row["role"] == "admin" and row["enabled"]:
            admins = con.execute("SELECT COUNT(*) FROM app_users WHERE role='admin' AND enabled=1").fetchone()[0]
            if admins <= 1:
                return False
        con.execute("UPDATE app_users SET enabled=?,updated_at=unixepoch() WHERE username=? COLLATE NOCASE",
                    (1 if enabled else 0, row["username"]))
    return True


def delete_user(username: str, actor: str) -> bool:
    with _connect() as con:
        _initialize(con)
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT username,role FROM app_users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
        if not row or row["username"].casefold() == actor.casefold():
            return False
        if row["role"] == "admin":
            admins = con.execute("SELECT COUNT(*) FROM app_users WHERE role='admin' AND enabled=1").fetchone()[0]
            if admins <= 1:
                return False
        con.execute("DELETE FROM app_users WHERE username=? COLLATE NOCASE", (username,))
        con.execute("DELETE FROM auth_sessions WHERE username=? COLLATE NOCASE", (row["username"],))
    return True


def revoke_user_sessions(username: str) -> None:
    with _connect() as con:
        _initialize(con)
        con.execute("UPDATE auth_sessions SET revoked_at=unixepoch() WHERE username=? COLLATE NOCASE AND revoked_at IS NULL", (username,))
