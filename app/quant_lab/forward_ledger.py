"""SQLite forward-prediction ledger for auditable out-of-sample evaluation."""
from __future__ import annotations
import os, sqlite3, json, time, uuid, math
from pathlib import Path
from typing import Any

def _db_path(path: str|None=None) -> str:
    return path or os.environ.get("ELIA_QUANT_LEDGER_DB","elia_quant_forward_ledger.sqlite3")

def _connect(path: str|None=None):
    db=_db_path(path)
    if db != ":memory:": Path(db).parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(db)
    con.execute("""CREATE TABLE IF NOT EXISTS forecasts(
      id TEXT PRIMARY KEY, created_ms INTEGER NOT NULL, symbol TEXT NOT NULL,
      cycle TEXT NOT NULL, horizon TEXT NOT NULL, reference_price REAL NOT NULL,
      probabilities_json TEXT NOT NULL, model_versions_json TEXT NOT NULL,
      spread_pips REAL, slippage_pips REAL, outcome_return REAL, outcome_class TEXT,
      resolved_ms INTEGER)""")
    con.commit()
    return con

def record_forecast(payload: dict[str,Any], path: str|None=None) -> dict[str,Any]:
    try:
        symbol=str(payload["symbol"]).upper(); cycle=str(payload["cycle"]).upper()
        horizon=str(payload["horizon"]); price=float(payload["reference_price"])
        probs=payload["probabilities"]; created=int(payload.get("created_ms") or time.time()*1000)
        if symbol not in ("EURUSD","GBPUSD","USDJPY") or cycle not in ("SCALP","SWING","MULTI_DAY") or not math.isfinite(price) or price<=0: raise ValueError()
        if not isinstance(probs,dict) or set(probs)!={"DOWN","FLAT","UP"}: raise ValueError()
        p={k:float(probs[k]) for k in probs}
        if any(not math.isfinite(v) or v<0 or v>1 for v in p.values()) or abs(sum(p.values())-1)>0.02: raise ValueError()
        spread=float(payload.get("spread_pips") or 0); slippage=float(payload.get("slippage_pips") or 0)
        if not math.isfinite(spread) or not math.isfinite(slippage) or spread<0 or slippage<0: raise ValueError()
    except (KeyError,TypeError,ValueError,OverflowError):
        return {"state":"INVALID","reason":"ساختار پیش‌بینی یا احتمال‌ها معتبر نیست"}
    ident=str(uuid.uuid4())
    con=_connect(path)
    try:
        existing = con.execute(
            "SELECT id FROM forecasts WHERE symbol=? AND cycle=? AND horizon=? AND created_ms=?",
            (symbol, cycle, horizon, created)
        ).fetchone()
        if existing:
            return {"state":"ALREADY_RECORDED","id":existing[0],"created_ms":created}
        con.execute("INSERT INTO forecasts(id,created_ms,symbol,cycle,horizon,reference_price,probabilities_json,model_versions_json,spread_pips,slippage_pips) VALUES(?,?,?,?,?,?,?,?,?,?)",
          (ident,created,symbol,cycle,horizon,price,json.dumps(p),json.dumps(payload.get("model_versions") or {}),spread,slippage))
        con.commit()
    finally: con.close()
    return {"state":"RECORDED","id":ident,"created_ms":created}

def resolve_forecast(ident: str, outcome_return: float, path: str|None=None) -> dict[str,Any]:
    try: value=float(outcome_return)
    except (TypeError,ValueError): return {"state":"INVALID"}
    if not math.isfinite(value): return {"state":"INVALID"}
    con=_connect(path)
    try:
        row=con.execute("SELECT symbol,reference_price,spread_pips,slippage_pips FROM forecasts WHERE id=?",(ident,)).fetchone()
        if not row: return {"state":"NOT_FOUND"}
        # Convert pair-specific pip costs to the same relative-return unit as outcome_return.
        from .pair_config import pip_size
        costs_pips=float(row[2] or 0)+float(row[3] or 0)
        reference_price=float(row[1])
        cost_return=(costs_pips*pip_size(str(row[0])))/reference_price
        net_value=value-cost_return
        cls="UP" if net_value>0 else "DOWN" if net_value<0 else "FLAT"
        con.execute("UPDATE forecasts SET outcome_return=?,outcome_class=?,resolved_ms=? WHERE id=?",
                    (net_value,cls,int(time.time()*1000),ident)); con.commit()
    finally: con.close()
    return {"state":"RESOLVED","id":ident,"outcome_class":cls,
            "gross_outcome_return":value,"net_outcome_return":net_value,
            "estimated_cost_return":cost_return}


def resolve_due_forecasts(snapshot: dict[str, Any], path: str|None=None) -> dict[str, Any]:
    """Resolve matured horizons from the first fully closed M15 candle at/after target time."""
    horizon_ms = {
        "30m": 30*60_000, "4h": 4*60*60_000, "24h": 24*60*60_000,
        "3d": 3*24*60*60_000, "7d": 7*24*60*60_000,
    }
    try:
        now_ms = int(snapshot.get("now_ms") or time.time()*1000)
    except (TypeError, ValueError, OverflowError):
        return {"state": "INVALID_SNAPSHOT_TIME", "resolved": 0}
    con = _connect(path)
    try:
        pending = con.execute(
            "SELECT id,symbol,horizon,created_ms,reference_price FROM forecasts WHERE outcome_class IS NULL"
        ).fetchall()
    finally:
        con.close()
    resolved = []
    bars_by_pair = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    for ident, symbol, horizon, created_ms, reference_price in pending:
        duration = horizon_ms.get(str(horizon))
        if duration is None or now_ms < int(created_ms) + duration:
            continue
        rows = ((bars_by_pair.get(symbol) or {}).get("M15") or [])
        candidates = []
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    ts = int(row.get("ts", row.get("timestamp")))
                    close = float(row.get("close"))
                    close_ms = ts + 15*60_000
                    if (row.get("complete") is True
                            and close_ms >= int(created_ms)+duration
                            and close_ms <= now_ms
                            and math.isfinite(close) and close > 0):
                        candidates.append((close_ms, close))
                except (TypeError, ValueError, OverflowError):
                    continue
        if not candidates or float(reference_price) <= 0:
            continue
        _, observed_close = min(candidates, key=lambda x: x[0])
        outcome_return = (observed_close-float(reference_price))/float(reference_price)
        result = resolve_forecast(ident, outcome_return, path=path)
        if result.get("state") == "RESOLVED":
            resolved.append({
                "id": ident, "symbol": symbol, "horizon": horizon,
                "observed_close": observed_close, **result
            })
    return {
        "state": "RESOLVED" if resolved else "NO_MATURED_FORECASTS",
        "resolved": len(resolved), "items": resolved,
        "method": "FIRST_FULLY_CLOSED_M15_AFTER_HORIZON",
        "execution_enabled": False,
    }


def ledger_metrics(path: str|None=None) -> dict[str,Any]:
    con=_connect(path)
    try:
        rows=con.execute("SELECT probabilities_json,outcome_class,spread_pips,slippage_pips FROM forecasts WHERE outcome_class IS NOT NULL").fetchall()
        total=con.execute("SELECT COUNT(*) FROM forecasts").fetchone()[0]
    finally: con.close()
    if not rows: return {"state":"NO_RESOLVED_FORECASTS","recorded":total,"resolved":0}
    brier=0.0; correct=0
    for raw,actual,spread,slip in rows:
        p=json.loads(raw); brier+=sum((p[k]-(1.0 if k==actual else 0.0))**2 for k in ("DOWN","FLAT","UP"))/3
        correct+=int(max(p,key=p.get)==actual)
    n=len(rows)
    return {"state":"METRICS_AVAILABLE","recorded":total,"resolved":n,
            "multiclass_brier":round(brier/n,6),"directional_class_accuracy":round(correct/n,4),
            "mean_spread_pips":round(sum(float(r[2] or 0) for r in rows)/n,4),
            "mean_slippage_pips":round(sum(float(r[3] or 0) for r in rows)/n,4),
            "warning":"معیارها توصیفی‌اند؛ تفکیک زمانی و مقایسه با baseline لازم است."}
