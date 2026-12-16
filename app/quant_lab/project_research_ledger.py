"""Project-isolated research signal ledgers for ELIA 98 and YK65.

Each project receives a separate SQLite file. No ELIA QUANT production signal
history table is read or written by this module.
"""
from __future__ import annotations
import json, os, sqlite3, time, uuid
from pathlib import Path

PROJECTS = {"elia98", "yk65"}

def _db(project: str) -> str:
    if project not in PROJECTS:
        raise ValueError("unsupported project")
    env_key = "ELIA98_LEDGER_DB" if project == "elia98" else "YK65_LEDGER_DB"
    default = f"/data/{project}_signal_ledger.sqlite3"
    return os.environ.get(env_key, default)

def _connect(project: str):
    path = _db(project)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""CREATE TABLE IF NOT EXISTS research_signals(
        id TEXT PRIMARY KEY, created_ms INTEGER NOT NULL, symbol TEXT NOT NULL,
        horizon TEXT NOT NULL, side TEXT NOT NULL, entry REAL, target REAL,
        lower_bound REAL, upper_bound REAL, state TEXT NOT NULL,
        scientific_status TEXT NOT NULL, payload_json TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_project_signal_time ON research_signals(created_ms DESC)")
    con.commit()
    return con

def record_project_signal(project: str, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    symbol = str(payload.get("symbol") or "")
    horizon = str(payload.get("horizon") or "")
    if symbol not in ("EURUSD", "GBPUSD") or horizon not in ("SCALP", "SWING", "MULTI_DAY"):
        raise ValueError("unsupported symbol or horizon")
    side = str(payload.get("side") or "WAIT").upper()
    if side not in ("BUY", "SELL", "WAIT"):
        side = "WAIT"
    now = int(time.time() * 1000)
    ident = str(payload.get("signal_id") or uuid.uuid4())
    con = _connect(project)
    try:
        con.execute("""INSERT OR IGNORE INTO research_signals
          (id,created_ms,symbol,horizon,side,entry,target,lower_bound,upper_bound,state,scientific_status,payload_json)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
          (ident, now, symbol, horizon, side, payload.get("entry"), payload.get("target"),
           payload.get("lower_bound"), payload.get("upper_bound"),
           str(payload.get("state") or "RESEARCH_ONLY"),
           str(payload.get("scientific_status") or "NOT_VALIDATED"),
           json.dumps(payload, ensure_ascii=False, sort_keys=True)))
        con.commit()
        return {"project_id": project, "signal_id": ident, "recorded": True}
    finally:
        con.close()

def list_project_signals(project: str, limit: int = 50) -> dict:
    con = _connect(project)
    try:
        rows = con.execute("SELECT * FROM research_signals ORDER BY created_ms DESC LIMIT ?",
                           (max(1, min(int(limit), 200)),)).fetchall()
        return {"project_id": project, "items": [
            {"signal_id": r["id"], "created_ms": r["created_ms"], "symbol": r["symbol"],
             "horizon": r["horizon"], "side": r["side"], "entry": r["entry"],
             "target": r["target"], "lower_bound": r["lower_bound"], "upper_bound": r["upper_bound"],
             "state": r["state"], "scientific_status": r["scientific_status"],
             "payload": json.loads(r["payload_json"])} for r in rows]}
    finally:
        con.close()
