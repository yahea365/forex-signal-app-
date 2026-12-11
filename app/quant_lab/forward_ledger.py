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
    con=_connect(path)
    try:
        existing=con.execute(
            "SELECT id FROM forecasts WHERE symbol=? AND cycle=? AND horizon=? AND created_ms=?",
            (symbol,cycle,horizon,created)
        ).fetchone()
        if existing:
            return {"state":"ALREADY_RECORDED","id":existing[0],"created_ms":created}
        ident=str(uuid.uuid4())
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
        row=con.execute("SELECT symbol,reference_price,spread_pips,slippage_pips,outcome_class FROM forecasts WHERE id=?",(ident,)).fetchone()
        if not row: return {"state":"NOT_FOUND"}
        if row[4] is not None:
            return {"state":"ALREADY_RESOLVED","id":ident,"outcome_class":row[4]}
        # Convert pair-specific pip costs to the same relative-return unit as outcome_return.
        pip_size=0.01 if str(row[0]).upper().endswith("JPY") else 0.0001
        costs_pips=float(row[2] or 0)+float(row[3] or 0)
        reference_price=float(row[1])
        if not math.isfinite(reference_price) or reference_price<=0:
            return {"state":"INVALID_REFERENCE_PRICE"}
        cost_return=(costs_pips*pip_size)/reference_price
        net_value=value-cost_return
        cls="UP" if net_value>0 else "DOWN" if net_value<0 else "FLAT"
        con.execute("UPDATE forecasts SET outcome_return=?,outcome_class=?,resolved_ms=? WHERE id=? AND outcome_class IS NULL",
                    (net_value,cls,int(time.time()*1000),ident)); con.commit()
    finally: con.close()
    return {"state":"RESOLVED","id":ident,"outcome_class":cls,
            "gross_outcome_return":value,"net_outcome_return":net_value,
            "estimated_cost_return":cost_return}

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
