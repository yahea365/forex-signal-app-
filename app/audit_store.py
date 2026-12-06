"""Small durable SQLite audit log for scans and distinct signal events.

This stores analysis output only. It has no broker/order tables or execution code.
"""
from __future__ import annotations
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "fx_app_history.sqlite3"


def _connect() -> sqlite3.Connection:
    path = Path(os.environ.get("FX_APP_DB_PATH", str(DEFAULT_DB)))
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def initialize() -> None:
    with _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            generated_at_ms INTEGER NOT NULL,
            recorded_at TEXT NOT NULL,
            strategy_version TEXT NOT NULL,
            signals INTEGER NOT NULL,
            waiting INTEGER NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS signal_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_key TEXT NOT NULL UNIQUE,
            symbol TEXT NOT NULL,
            mode TEXT NOT NULL,
            side TEXT NOT NULL,
            score INTEGER,
            entry REAL,
            stop_loss REAL,
            recorded_at TEXT NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_signal_events_recorded ON signal_events(recorded_at);
        CREATE INDEX IF NOT EXISTS idx_scans_recorded ON scans(recorded_at);
        """)


def _signal_key(symbol: str, mode: str, item: dict[str, Any]) -> str:
    material = {
        "symbol": symbol, "mode": mode, "side": item.get("side"),
        "entry": item.get("entry"), "stop_loss": item.get("stop_loss"),
        "targets": item.get("take_profits"),
    }
    raw = json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def record_scan(result: dict[str, Any], recorded_at: str) -> dict[str, int]:
    initialize()
    summary = result.get("summary") or {}
    inserted_signals = 0
    with _connect() as con:
        con.execute(
            "INSERT INTO scans(generated_at_ms,recorded_at,strategy_version,signals,waiting,payload_json) VALUES(?,?,?,?,?,?)",
            (int(result.get("generated_at_ms", 0)), recorded_at, "signal-engine-v2",
             int(summary.get("signals", 0)), int(summary.get("waiting", 0)),
             json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        )
        for symbol, modes in (result.get("symbols") or {}).items():
            for mode, item in (modes or {}).items():
                if item.get("status") != "SIGNAL":
                    continue
                key = _signal_key(symbol, mode, item)
                cur = con.execute(
                    "INSERT OR IGNORE INTO signal_events(event_key,symbol,mode,side,score,entry,stop_loss,recorded_at,payload_json) VALUES(?,?,?,?,?,?,?,?,?)",
                    (key, symbol, mode, str(item.get("side", "")), item.get("score"),
                     item.get("entry"), item.get("stop_loss"), recorded_at,
                     json.dumps(item, ensure_ascii=False, separators=(",", ":")))
                )
                inserted_signals += cur.rowcount
    return {"scan_saved": 1, "new_signal_events": inserted_signals}


def get_signal_history(limit: int = 200) -> dict[str, Any]:
    initialize()
    limit = max(1, min(int(limit), 500))
    with _connect() as con:
        rows = con.execute(
            "SELECT symbol,mode,side,score,entry,stop_loss,recorded_at,payload_json FROM signal_events ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    items = []
    for row in rows:
        items.append({"symbol": row["symbol"], "mode": row["mode"], "side": row["side"],
                      "score": row["score"], "entry": row["entry"], "stop_loss": row["stop_loss"],
                      "recorded_at": row["recorded_at"], "result": json.loads(row["payload_json"])})
    return {"items": items, "count": len(items), "persistent": True}


def get_scan_history(limit: int = 100) -> dict[str, Any]:
    initialize()
    limit = max(1, min(int(limit), 500))
    with _connect() as con:
        rows = con.execute(
            "SELECT id,generated_at_ms,recorded_at,strategy_version,signals,waiting FROM scans ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()
    return {"items": [dict(r) for r in rows], "count": len(rows), "persistent": True}
