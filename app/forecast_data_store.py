"""Small SQLite cache for real historical forecast candles."""
from __future__ import annotations
import json, os, sqlite3
from pathlib import Path
from datetime import datetime, timezone

def _db_path():
    configured=os.environ.get("FX_FORECAST_DB_PATH","").strip()
    if not configured:
        configured=os.environ.get("FX_APP_DB_PATH","").strip()
    if configured:
        return Path(configured).expanduser()
    return Path(__file__).resolve().parents[1]/"data"/"fx_app_history.sqlite3"

def save_forecast_candles(candles, source="historical FX feed"):
    path=_db_path(); path.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(path,timeout=10) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS forecast_candles(
          symbol TEXT NOT NULL, timeframe TEXT NOT NULL, ts INTEGER NOT NULL,
          candle_json TEXT NOT NULL, source TEXT NOT NULL, updated_at TEXT NOT NULL,
          PRIMARY KEY(symbol,timeframe,ts))""")
        stamp=datetime.now(timezone.utc).isoformat()
        for symbol,rows in (candles or {}).items():
            for row in rows:
                con.execute("""INSERT INTO forecast_candles VALUES(?,?,?,?,?,?)
                  ON CONFLICT(symbol,timeframe,ts) DO UPDATE SET
                  candle_json=excluded.candle_json,source=excluded.source,updated_at=excluded.updated_at""",
                  (symbol,"M15",int(row["ts"]),json.dumps(row,separators=(",",":")),str(source),stamp))
        con.execute("DELETE FROM forecast_candles WHERE timeframe='M15' AND ts < ?",
                    (int(datetime.now(timezone.utc).timestamp()*1000)-45*86400000,))
    return True

def load_forecast_candles():
    path=_db_path()
    if not path.exists(): return {}
    try:
        with sqlite3.connect(path,timeout=5) as con:
            con.execute("""CREATE TABLE IF NOT EXISTS forecast_candles(
              symbol TEXT NOT NULL, timeframe TEXT NOT NULL, ts INTEGER NOT NULL,
              candle_json TEXT NOT NULL, source TEXT NOT NULL, updated_at TEXT NOT NULL,
              PRIMARY KEY(symbol,timeframe,ts))""")
            rows=con.execute("SELECT symbol,candle_json FROM forecast_candles WHERE timeframe='M15' ORDER BY ts").fetchall()
        out={}
        for symbol,raw in rows: out.setdefault(symbol,[]).append(json.loads(raw))
        return out
    except (sqlite3.Error,ValueError,TypeError):
        return {}
