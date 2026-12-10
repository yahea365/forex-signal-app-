"""Persistent, deduplicated ELIA QUANT signal lifecycle tracker (research only)."""
from __future__ import annotations
import json, os, sqlite3, time, uuid
from pathlib import Path
from typing import Any

def _path(path: str | None = None) -> str:
    return path or os.environ.get("ELIA_QUANT_SIGNAL_DB", "/data/elia_quant_signal_history.sqlite3")

def _connect(path: str | None = None):
    db = _path(path)
    if db != ":memory:":
        Path(db).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS signals(
      id TEXT PRIMARY KEY, created_ms INTEGER NOT NULL, updated_ms INTEGER NOT NULL,
      symbol TEXT NOT NULL, cycle TEXT NOT NULL, engine TEXT NOT NULL,
      direction TEXT NOT NULL, entry REAL NOT NULL, stop_loss REAL,
      take_profits_json TEXT NOT NULL, current_target INTEGER NOT NULL DEFAULT 0,
      status TEXT NOT NULL, outcome_price REAL, reason TEXT,
      fingerprint TEXT NOT NULL, raw_json TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_ms DESC)")
    con.execute("""CREATE TABLE IF NOT EXISTS scans(
      id INTEGER PRIMARY KEY AUTOINCREMENT, created_ms INTEGER NOT NULL,
      snapshot_signature TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
      signal_count INTEGER NOT NULL, quote_summary_json TEXT NOT NULL,
      analysis_summary_json TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_scans_created ON scans(created_ms DESC)")
    con.commit()
    return con

def _price(snapshot: dict[str, Any], symbol: str, direction: str) -> float | None:
    q = ((snapshot.get("quotes") or {}).get(symbol) or {})
    try:
        # Exit side: BUY closes at bid; SELL closes at ask.
        value = float(q["bid"] if direction == "BUY" else q["ask"])
        return value if value > 0 else None
    except (KeyError, TypeError, ValueError):
        return None

def _crossed(direction: str, price: float, level: float, is_stop: bool) -> bool:
    if direction == "BUY":
        return price <= level if is_stop else price >= level
    return price >= level if is_stop else price <= level

def update_signal_history(analysis: dict[str, Any], snapshot: dict[str, Any],
                          path: str | None = None) -> dict[str, Any]:
    now = int(time.time() * 1000)
    con = _connect(path)
    created = []
    transitions = []
    try:
        # First resolve currently open records using the latest executable quote side.
        rows = con.execute("SELECT * FROM signals WHERE status IN ('OPEN','TP1','TP2')").fetchall()
        for row in rows:
            targets = json.loads(row["take_profits_json"])
            target_index = int(row["current_target"])
            stop = row["stop_loss"]
            status = row["status"]
            new_status = status
            reason = None
            raw = json.loads(row["raw_json"])
            ttl = max(1, int(raw.get("expires_minutes") or 1440))
            # Expiry is time-based and still applies when a quote is temporarily missing.
            price = _price(snapshot, row["symbol"], row["direction"])
            if now - int(row["created_ms"]) >= ttl * 60_000:
                new_status, reason = "EXPIRED", "اعتبار زمانی سیگنال پایان یافت"
            elif price is None:
                continue
            # Conservative ordering: a quote beyond SL is recorded as SL.
            # A single quote cannot prove the intraperiod order of SL/TP.
            elif stop is not None and _crossed(row["direction"], price, float(stop), True):
                new_status, reason = "SL", "حد ضرر لمس شد"
            else:
                # One polling interval may jump across several target levels.
                while target_index < len(targets) and _crossed(
                    row["direction"], price, float(targets[target_index]), False
                ):
                    target_index += 1
                if target_index > int(row["current_target"]):
                    if target_index >= len(targets):
                        new_status = f"TP{target_index}_DONE"
                        reason = f"تمام {target_index} هدف لمس شد"
                    else:
                        new_status = f"TP{target_index}"
                        reason = f"هدف {target_index} لمس شد"
            if new_status != status:
                con.execute("UPDATE signals SET status=?,current_target=?,updated_ms=?,outcome_price=?,reason=? WHERE id=?",
                    (new_status, target_index, now, price, reason, row["id"]))
                transitions.append({"id": row["id"], "symbol": row["symbol"], "direction": row["direction"],
                                    "status": new_status, "price": price, "reason": reason, "updated_ms": now})
        # Insert only genuinely new engine-specific signals. Identical active setups are deduplicated.
        for symbol, item in (analysis.get("symbols") or {}).items():
            for sig in item.get("signals") or []:
                direction = str(sig.get("direction", "")).upper()
                if direction not in ("BUY", "SELL"):
                    continue
                try:
                    entry = float(sig["entry"])
                    stop = float(sig["stop_loss"]) if sig.get("stop_loss") is not None else None
                    targets = [float(x) for x in (sig.get("take_profits") or [])]
                    if entry <= 0 or not targets:
                        continue
                except (KeyError, TypeError, ValueError):
                    continue
                cycle = str(sig.get("cycle") or sig.get("engine") or "SCALP").upper()
                engine = str(sig.get("engine") or cycle).upper()
                # One active setup per symbol/cycle/engine/direction; tick-level entry drift must not duplicate it.
                fp = "|".join((symbol, cycle, engine, direction))
                existing = con.execute("SELECT id FROM signals WHERE fingerprint=? AND status IN ('OPEN','TP1','TP2')", (fp,)).fetchone()
                if existing:
                    continue
                cooldown = 15 if "SCALP" in cycle else 240 if "SWING" in cycle else 1440
                recent = con.execute("SELECT created_ms FROM signals WHERE fingerprint=? ORDER BY created_ms DESC LIMIT 1", (fp,)).fetchone()
                if recent and now - int(recent["created_ms"]) < cooldown * 60_000:
                    continue
                ident = str(uuid.uuid4())
                con.execute("""INSERT INTO signals(id,created_ms,updated_ms,symbol,cycle,engine,direction,entry,
                  stop_loss,take_profits_json,current_target,status,fingerprint,raw_json)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (ident, now, now, symbol, cycle, engine, direction, entry, stop,
                   json.dumps(targets), 0, "OPEN", fp, json.dumps(sig, ensure_ascii=False)))
                created.append({"id": ident, "symbol": symbol, "cycle": cycle, "engine": engine,
                                "direction": direction, "entry": entry, "stop_loss": stop,
                                "take_profits": targets, "status": "OPEN", "created_ms": now})
        con.commit()
    finally:
        con.close()
    return {"created": created, "transitions": transitions, "created_count": len(created),
            "transition_count": len(transitions), "execution_enabled": False}

def list_signal_history(limit: int = 100, since_ms: int = 0, path: str | None = None) -> dict[str, Any]:
    con = _connect(path)
    try:
        rows = con.execute("SELECT * FROM signals WHERE created_ms>=? ORDER BY created_ms DESC LIMIT ?",
                           (int(since_ms), max(1, min(int(limit), 300)))).fetchall()
        total = con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
        open_count = con.execute("SELECT COUNT(*) FROM signals WHERE status IN ('OPEN','TP1','TP2')").fetchone()[0]
        items = []
        for r in rows:
            items.append({"id": r["id"], "created_ms": r["created_ms"], "updated_ms": r["updated_ms"],
              "symbol": r["symbol"], "cycle": r["cycle"], "engine": r["engine"], "direction": r["direction"],
              "entry": r["entry"], "stop_loss": r["stop_loss"], "take_profits": json.loads(r["take_profits_json"]),
              "current_target": r["current_target"], "status": r["status"], "outcome_price": r["outcome_price"],
              "reason": r["reason"]})
    finally:
        con.close()
    return {"total": total, "open": open_count, "items": items, "execution_enabled": False}

def record_scan(analysis: dict[str, Any], snapshot: dict[str, Any],
                signature: str, path: str | None = None) -> dict[str, Any]:
    now = int(time.time() * 1000)
    symbols = analysis.get("symbols") or {}
    signal_count = sum(len(item.get("signals") or []) for item in symbols.values())
    quotes = {}
    for symbol, quote in (snapshot.get("quotes") or {}).items():
        if isinstance(quote, dict):
            quotes[symbol] = {"bid": quote.get("bid"), "ask": quote.get("ask"),
                              "ts": quote.get("ts"), "source": quote.get("source")}
    core = analysis.get("eight_core") or {}
    core_summary = core.get("summary", {}) if isinstance(core, dict) else {}
    summary = {"symbols": {symbol: {"status": item.get("market_status", item.get("status", "WAIT")),
                                    "signals": len(item.get("signals") or []),
                                    "blocked_reasons": item.get("blocked_reasons") or []}
                           for symbol, item in symbols.items() if isinstance(item, dict)},
               "eight_core": core_summary if isinstance(core_summary, dict) else {}}
    con = _connect(path)
    try:
        cur = con.execute("""INSERT OR IGNORE INTO scans(created_ms,snapshot_signature,status,
          signal_count,quote_summary_json,analysis_summary_json) VALUES(?,?,?,?,?,?)""",
          (now, signature, str(analysis.get("status") or "WAIT"), signal_count,
           json.dumps(quotes, ensure_ascii=False), json.dumps(summary, ensure_ascii=False)))
        con.execute("DELETE FROM scans WHERE id NOT IN (SELECT id FROM scans ORDER BY created_ms DESC LIMIT 1000)")
        con.commit()
        return {"recorded": cur.rowcount == 1, "created_ms": now, "signal_count": signal_count}
    finally:
        con.close()

def list_scan_history(limit: int = 100, path: str | None = None) -> dict[str, Any]:
    con = _connect(path)
    try:
        rows = con.execute("SELECT * FROM scans ORDER BY created_ms DESC LIMIT ?",
                           (max(1, min(int(limit), 300)),)).fetchall()
        total = con.execute("SELECT COUNT(*) FROM scans").fetchone()[0]
        items = [{"id": r["id"], "created_ms": r["created_ms"], "status": r["status"],
                  "signal_count": r["signal_count"],
                  "quotes": json.loads(r["quote_summary_json"]),
                  "summary": json.loads(r["analysis_summary_json"])} for r in rows]
    finally:
        con.close()
    return {"total": total, "items": items, "execution_enabled": False}
