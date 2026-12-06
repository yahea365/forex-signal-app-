"""SQLite-backed atomic request throttling for the documented single-replica cloud mode.

Client identifiers are SHA-256 digests, never stored as raw IP addresses. SQLite
BEGIN IMMEDIATE serializes decisions across threads/processes sharing this local volume.
This is not a distributed limiter and must not be used over network filesystems.
"""
from __future__ import annotations
import hashlib
import os
import sqlite3
import time
from pathlib import Path
from threading import RLock

class SQLiteSlidingWindowLimiter:
    def __init__(self, path: str | Path, *, max_events: int = 200_000, clock=time.time):
        self.path = Path(path).expanduser()
        if max_events < 100:
            raise ValueError("max_events must be at least 100")
        self.max_events = int(max_events)
        self.clock = clock
        self._lock = RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("""CREATE TABLE IF NOT EXISTS request_limit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_hash TEXT NOT NULL,
                route TEXT NOT NULL,
                event_ts REAL NOT NULL,
                admitted INTEGER NOT NULL CHECK(admitted IN (0,1))
            )""")
            con.execute("CREATE INDEX IF NOT EXISTS idx_rl_key_route_time ON request_limit_events(key_hash,route,event_ts)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_rl_time ON request_limit_events(event_ts)")

    def _connect(self):
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.execute("PRAGMA busy_timeout=10000")
        return con

    def check(self, key: tuple[str, str], *, limit: int, window_seconds: float) -> tuple[bool, int]:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window_seconds must be positive")
        peer, route = str(key[0]), str(key[1])
        key_hash = hashlib.sha256(peer.encode("utf-8", "replace")).hexdigest()
        now = float(self.clock())
        cutoff = now - float(window_seconds)
        with self._lock, self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM request_limit_events WHERE event_ts < ?", (now - 86400,))
            total_before = int(con.execute("SELECT COUNT(*) FROM request_limit_events").fetchone()[0])
            if total_before >= self.max_events:
                # Never evict active decisions to make room: capacity exhaustion is fail-closed.
                con.commit()
                return False, 60
            row = con.execute("SELECT COUNT(*), MIN(event_ts) FROM request_limit_events "
                              "WHERE key_hash=? AND route=? AND event_ts>? AND admitted=1",
                              (key_hash, route, cutoff)).fetchone()
            count, oldest = int(row[0]), row[1]
            admitted = count < limit
            retry = 0 if admitted else max(1, int(float(oldest) + window_seconds - now + 0.999))
            con.execute("INSERT INTO request_limit_events(key_hash,route,event_ts,admitted) VALUES(?,?,?,?)",
                        (key_hash, route, now, int(admitted)))
            con.commit()
            return admitted, retry

    def metrics(self) -> dict:
        cutoff = float(self.clock()) - 86400
        with self._connect() as con:
            rows = con.execute("SELECT route, admitted, COUNT(*) FROM request_limit_events "
                               "WHERE event_ts>=? GROUP BY route, admitted ORDER BY route, admitted", (cutoff,)).fetchall()
        result: dict[str, dict[str, int]] = {}
        for route, admitted, count in rows:
            result.setdefault(route, {"allowed_24h": 0, "blocked_24h": 0})[
                "allowed_24h" if admitted else "blocked_24h"] = int(count)
        return {"window": "24h", "routes": result, "client_identifiers_stored": "sha256_only"}

__all__ = ["SQLiteSlidingWindowLimiter"]
