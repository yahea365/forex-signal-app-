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
        CREATE TABLE IF NOT EXISTS daily_signal_audits (
            audit_date TEXT PRIMARY KEY,
            generated_at TEXT NOT NULL,
            report_json TEXT NOT NULL
        );
        """)


def _signal_key(symbol: str, mode: str, item: dict[str, Any]) -> str:
    # Stable identity is the closed execution-timeframe candle, not moving
    # quote/entry/SL values seen during each one-minute rescan.
    signal_id = item.get("signal_id")
    if isinstance(signal_id, str) and signal_id.strip():
        return hashlib.sha256(signal_id.strip().encode("utf-8")).hexdigest()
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
            (int(result.get("generated_at_ms", 0)), recorded_at, str(result.get("strategy_version") or "signal-engine-v2.1"),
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


def get_recent_signal_events(limit: int = 50) -> dict[str, Any]:
    """Return stable identities for current-core signal events; no scan is triggered."""
    initialize()
    limit = max(1, min(int(limit), 100))
    with _connect() as con:
        rows = con.execute(
            "SELECT event_key,symbol,mode,side,score,entry,stop_loss,recorded_at,payload_json "
            "FROM signal_events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    items = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        items.append({
            "id": row["event_key"], "symbol": row["symbol"], "mode": row["mode"],
            "direction": row["side"], "score": row["score"], "entry": row["entry"],
            "stop_loss": row["stop_loss"],
            "take_profits": payload.get("take_profits") or payload.get("targets") or [],
            "recorded_at": row["recorded_at"], "payload": payload,
        })
    return {"items": items, "count": len(items), "persistent": True}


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


def get_daily_signal_audit() -> dict[str, Any]:
    """Build a daily structural QA report; it does not claim to verify market outcomes."""
    from datetime import datetime, timezone

    initialize()
    now = datetime.now(timezone.utc)
    audit_date = now.date().isoformat()
    day_start = datetime.combine(now.date(), datetime.min.time(), tzinfo=timezone.utc).isoformat()
    with _connect() as con:
        rows = con.execute(
            "SELECT symbol,mode,side,score,entry,stop_loss,recorded_at,payload_json "
            "FROM signal_events WHERE recorded_at>=? ORDER BY id DESC", (day_start,)
        ).fetchall()

    findings: list[dict[str, Any]] = []
    reviewed: list[dict[str, Any]] = []
    for row in rows:
        payload = json.loads(row["payload_json"] or "{}")
        symbol, mode, side = row["symbol"], row["mode"], row["side"].upper()
        entry, stop = row["entry"], row["stop_loss"]
        targets = payload.get("take_profits") or payload.get("targets") or []
        problems: list[str] = []
        if side not in ("BUY", "SELL"):
            problems.append("جهت سیگنال نامعتبر است")
        if entry is None or stop is None:
            problems.append("قیمت ورود یا حد ضرر ثبت نشده است")
        elif side == "BUY" and float(stop) >= float(entry):
            problems.append("حد ضرر خرید باید پایین‌تر از ورود باشد")
        elif side == "SELL" and float(stop) <= float(entry):
            problems.append("حد ضرر فروش باید بالاتر از ورود باشد")
        if not targets:
            problems.append("هدف قیمتی ثبت نشده است")
        else:
            try:
                first_target = float(targets[0])
                if entry is not None and ((side == "BUY" and first_target <= float(entry)) or
                                          (side == "SELL" and first_target >= float(entry))):
                    problems.append("جهت هدف اول با جهت سیگنال سازگار نیست")
                if entry is not None and stop is not None:
                    risk = abs(float(entry) - float(stop))
                    reward = abs(first_target - float(entry))
                    if risk > 0 and reward / risk < 1.0:
                        problems.append("نسبت سود به زیان هدف اول کمتر از ۱ است")
            except (TypeError, ValueError, IndexError):
                problems.append("مقدار هدف قیمتی نامعتبر است")
        try:
            score = int(row["score"]) if row["score"] is not None else None
            if score is not None and not 0 <= score <= 100:
                problems.append("امتیاز سیگنال خارج از بازه ۰ تا ۱۰۰ است")
        except (TypeError, ValueError):
            problems.append("امتیاز سیگنال نامعتبر است")
        item = {"symbol": symbol, "mode": mode, "side": side,
                "score": row["score"], "recorded_at": row["recorded_at"],
                "problems": problems}
        reviewed.append(item)
        for problem in problems:
            findings.append({**item, "problem": problem})

    report = {
        "audit_date_utc": audit_date,
        "generated_at": now.isoformat(),
        "reviewed_signals": len(reviewed),
        "signals_with_findings": sum(1 for x in reviewed if x["problems"]),
        "finding_count": len(findings),
        "findings": findings,
        "signals": reviewed,
        "status": "FINDINGS" if findings else ("NO_SIGNALS" if not reviewed else "STRUCTURE_OK"),
        "scope": "بررسی ساختار سیگنال‌ها: ورود، حد ضرر، هدف، جهت و نسبت سود به زیان.",
        "limitation": "این گزارش به‌تنهایی برد یا باخت واقعی سیگنال را اثبات نمی‌کند؛ برای سنجش نتیجه بازار باید داده قیمت پس از صدور سیگنال نیز ذخیره و تطبیق داده شود.",
        "share_instruction": "گزارش را کپی و در گفت‌وگو با دستیار ارسال کنید تا ایرادها بررسی و اصلاح شوند."
    }
    encoded = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    with _connect() as con:
        con.execute(
            "INSERT INTO daily_signal_audits(audit_date,generated_at,report_json) VALUES(?,?,?) "
            "ON CONFLICT(audit_date) DO UPDATE SET generated_at=excluded.generated_at, report_json=excluded.report_json",
            (audit_date, now.isoformat(), encoded)
        )
    return report
