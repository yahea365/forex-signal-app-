"""Durable, revocable bearer-session registry backed by the app SQLite database.

A single application instance is supported. Use a shared transactional session
store before running multiple replicas; SQLite on network filesystems is not
considered a safe distributed session backend.
"""
from __future__ import annotations
import os
import sqlite3
from pathlib import Path

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "fx_app_history.sqlite3"

def _connect() -> sqlite3.Connection:
    path = Path(os.environ.get("FX_APP_DB_PATH", str(_DEFAULT_DB))).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.execute("PRAGMA busy_timeout=10000")
    return con

def _initialize(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS auth_sessions (
        jti TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at INTEGER NOT NULL,
        created_at INTEGER NOT NULL, revoked_at INTEGER)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(username, created_at)")

def create_session(jti: str, username: str, expires_at: int, created_at: int) -> None:
    with _connect() as con:
        _initialize(con)
        # Serialize issuance + pruning so simultaneous logins cannot exceed the
        # configured active-session cap. The transaction is committed as a unit.
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM auth_sessions WHERE expires_at <= ? OR revoked_at IS NOT NULL", (created_at,))
        con.execute("INSERT INTO auth_sessions(jti,username,expires_at,created_at,revoked_at) VALUES(?,?,?,?,NULL)",
                    (jti, username, int(expires_at), int(created_at)))
        # Bound the number of simultaneously valid sessions for this single operator.
        con.execute("DELETE FROM auth_sessions WHERE username=? AND jti NOT IN "
                    "(SELECT jti FROM auth_sessions WHERE username=? AND revoked_at IS NULL "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 5)", (username, username))

def session_is_active(jti: str, username: str, expires_at: int, now: int) -> bool:
    with _connect() as con:
        _initialize(con)
        row = con.execute("SELECT 1 FROM auth_sessions WHERE jti=? AND username=? "
                          "AND expires_at=? AND expires_at>? AND revoked_at IS NULL",
                          (jti, username, int(expires_at), int(now))).fetchone()
        return row is not None

def revoke_session(jti: str) -> bool:
    with _connect() as con:
        _initialize(con)
        cur = con.execute("UPDATE auth_sessions SET revoked_at=unixepoch() WHERE jti=? AND revoked_at IS NULL", (jti,))
        return cur.rowcount == 1
