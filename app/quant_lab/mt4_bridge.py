"""ELIA QUANT -> MT4 execution queue.

Mount with: app.include_router(router)
Set ELIA_MT4_TOKEN and ELIA_SIGNAL_INGEST_TOKEN to independent random secrets.
Use a persistent ELIA_MT4_DB path on Railway. Never expose the ingest endpoint publicly
without its separate secret. The MT4 EA must be configured with the same account token.
"""
from __future__ import annotations
import json, os, sqlite3, time, uuid, secrets
from typing import Literal
from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/mt4", tags=["mt4-execution"])
DEFAULT_DB = "/data/elia_mt4.sqlite3"

def _db():
    db_path = os.getenv("ELIA_MT4_DB", DEFAULT_DB)
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    c = sqlite3.connect(db_path, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS signals(
      id TEXT PRIMARY KEY, source TEXT NOT NULL, symbol TEXT NOT NULL, mode TEXT NOT NULL,
      side TEXT NOT NULL, entry REAL NOT NULL DEFAULT 0, sl REAL NOT NULL, tp REAL NOT NULL, created REAL NOT NULL,
      expires REAL NOT NULL, status TEXT NOT NULL DEFAULT 'queued', payload TEXT NOT NULL, lease_until REAL NOT NULL DEFAULT 0, leased_account INTEGER, leased_server TEXT, risk_multiplier REAL NOT NULL DEFAULT 1.0)""")
    columns={row[1] for row in c.execute("PRAGMA table_info(signals)").fetchall()}
    if "entry" not in columns:
        c.execute("ALTER TABLE signals ADD COLUMN entry REAL NOT NULL DEFAULT 0")
    if "lease_until" not in columns:
        c.execute("ALTER TABLE signals ADD COLUMN lease_until REAL NOT NULL DEFAULT 0")
    if "leased_account" not in columns:
        c.execute("ALTER TABLE signals ADD COLUMN leased_account INTEGER")
    if "leased_server" not in columns:
        c.execute("ALTER TABLE signals ADD COLUMN leased_server TEXT")
    if "risk_multiplier" not in columns:
        c.execute("ALTER TABLE signals ADD COLUMN risk_multiplier REAL NOT NULL DEFAULT 1.0")
    c.execute("""CREATE TABLE IF NOT EXISTS accounts(
      account INTEGER NOT NULL, server TEXT NOT NULL, symbol TEXT NOT NULL,
      last_seen REAL NOT NULL, PRIMARY KEY(account,server,symbol))""")
    c.execute("""CREATE TABLE IF NOT EXISTS executions(
      signal_id TEXT PRIMARY KEY, account INTEGER NOT NULL, ticket INTEGER NOT NULL,
      status TEXT NOT NULL, created REAL NOT NULL)""")
    return c

def _auth(value: str | None, env: str):
    expected=os.getenv(env, "")
    if len(expected)<24 or not value or not secrets.compare_digest(value, "Bearer "+expected):
        raise HTTPException(401, "invalid bridge credentials")

class SignalIn(BaseModel):
    source: Literal["elia_quant"]
    symbol: str = Field(pattern=r"^(EURUSD|GBPUSD|USDJPY)$")
    mode: Literal["scalp","swing","multiday"]
    side: Literal["BUY","SELL"]
    entry: float = Field(gt=0)
    sl: float = Field(gt=0)
    tp: float = Field(gt=0)
    risk_multiplier: float = Field(default=1.0, ge=0.1, le=1.0)
    ttl_seconds: int = Field(default=90, ge=5, le=86400)
    signal_id: str | None = None

class AckIn(BaseModel):
    signal_id: str
    ticket: int = Field(gt=0)
    status: Literal["executed","rejected"]
    account: int = Field(gt=0)
    server: str = Field(min_length=1,max_length=128)

@router.post("/signals")
def publish_signal(body: SignalIn, authorization: str | None = Header(default=None)):
    _auth(authorization, "ELIA_SIGNAL_INGEST_TOKEN")
    sid=body.signal_id or str(uuid.uuid4())
    now=time.time()
    data=body.model_dump()
    c=_db()
    try:
        c.execute("INSERT INTO signals(id,source,symbol,mode,side,entry,sl,tp,risk_multiplier,created,expires,status,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
          (sid,body.source,body.symbol,body.mode,body.side,body.entry,body.sl,body.tp,body.risk_multiplier,now,now+body.ttl_seconds,"queued",json.dumps(data)))
        c.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(409,"duplicate signal_id")
    finally: c.close()
    return {"signal_id":sid,"status":"queued"}

@router.get("/poll")
def poll(account: int=Query(gt=0), server: str=Query(min_length=1,max_length=128),
         symbol: str=Query(pattern=r"^(EURUSD|GBPUSD|USDJPY)$"),
         authorization: str | None=Header(default=None)):
    _auth(authorization,"ELIA_MT4_TOKEN")
    now=time.time(); c=_db()
    try:
        c.execute("INSERT INTO accounts VALUES(?,?,?,?) ON CONFLICT(account,server,symbol) DO UPDATE SET last_seen=excluded.last_seen",
                  (account,server,symbol,now))
        c.commit()
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE signals SET status='expired' WHERE status IN ('queued','delivered') AND expires<?",(now,))
        c.execute("UPDATE signals SET status='queued', lease_until=0, leased_account=NULL, leased_server=NULL WHERE status='delivered' AND lease_until<?",(now,))
        row=c.execute("SELECT * FROM signals WHERE status='queued' AND symbol=? AND expires>? ORDER BY created LIMIT 1",(symbol,now)).fetchone()
        if row:
            c.execute("UPDATE signals SET status='delivered', lease_until=?, leased_account=?, leased_server=? WHERE id=? AND status='queued'",(now+45,account,server,row["id"]))
        c.commit()
        if not row:return {"status":"empty"}
        return {"status":"queued","signal_id":row["id"],"source":row["source"],"mode":row["mode"],
                "side":row["side"],"symbol":row["symbol"],"entry":row["entry"],"sl":row["sl"],"tp":row["tp"],"risk_multiplier":row["risk_multiplier"],"expires_at":row["expires"]}
    finally:c.close()

@router.post("/ack")
def acknowledge(body: AckIn, authorization: str | None=Header(default=None)):
    _auth(authorization,"ELIA_MT4_TOKEN")
    c=_db()
    try:
        row=c.execute("SELECT status,leased_account,leased_server FROM signals WHERE id=?",(body.signal_id,)).fetchone()
        if not row:raise HTTPException(404,"unknown signal")
        if row["status"]!="delivered":raise HTTPException(409,"signal is not leased or already consumed")
        if row["leased_account"]!=body.account or row["leased_server"]!=body.server:raise HTTPException(403,"signal lease belongs to another MT4 account/server")
        c.execute("INSERT INTO executions VALUES(?,?,?,?,?)",(body.signal_id,body.account,body.ticket,body.status,time.time()))
        c.execute("UPDATE signals SET status=? WHERE id=?",(body.status,body.signal_id))
        c.commit()
        return {"ok":True,"signal_id":body.signal_id,"status":body.status}
    except sqlite3.IntegrityError:
        raise HTTPException(409,"duplicate execution")
    finally:c.close()


def enqueue_active_signals(analysis: dict) -> dict:
    """Queue only Meta-Controller ACTIVE technical candidates; research observers never vote."""
    if len(os.getenv("ELIA_MT4_TOKEN", "")) < 24:
        return {"state":"DISABLED_NOT_CONFIGURED","queued":0,"reason":"ELIA_MT4_TOKEN_NOT_CONFIGURED"}
    decisions=((analysis.get("meta_governance") or {}).get("decisions") or [])
    symbols=analysis.get("symbols") or {}
    now=time.time()
    queued=0
    skipped=0
    c=_db()
    try:
        for decision in decisions:
            if not isinstance(decision,dict) or str(decision.get("decision","")).upper()!="ACTIVE":
                skipped+=1
                continue
            symbol=str(decision.get("symbol") or "").upper()
            rows=(symbols.get(symbol) or {}).get("signals") or []
            try:
                index=int(decision.get("candidate_index"))
                signal=rows[index]
            except (TypeError,ValueError,IndexError):
                skipped+=1
                continue
            if not isinstance(signal,dict):
                skipped+=1
                continue
            if symbol=="USDJPY" and (signal.get("usd_jpy_eligibility") or {}).get("state")!="ELIGIBLE_FOR_META_REVIEW":
                skipped+=1
                continue
            cycle=str(signal.get("cycle") or signal.get("engine") or "").upper()
            mode="multiday" if "MULTI" in cycle else "swing" if "SWING" in cycle else "scalp"
            side=str(signal.get("direction") or "").upper()
            try:
                entry=float(signal["entry"]); sl=float(signal["stop_loss"])
                targets=signal.get("take_profits") or []
                tp=float(targets[0])
            except (KeyError,TypeError,ValueError,IndexError,OverflowError):
                skipped+=1
                continue
            if side not in ("BUY","SELL") or min(entry,sl,tp)<=0:
                skipped+=1
                continue
            if (side=="BUY" and not sl<entry<tp) or (side=="SELL" and not tp<entry<sl):
                skipped+=1
                continue
            motor=str(signal.get("motor_id") or signal.get("engine") or "ELIA")
            risk_governance=signal.get("risk_governance") if isinstance(signal.get("risk_governance"),dict) else {}
            try:
                risk_multiplier=max(0.1,min(1.0,float(risk_governance.get("risk_budget_multiplier",1.0))))
            except (TypeError,ValueError,OverflowError):
                risk_multiplier=1.0
            identity=json.dumps([symbol,mode,motor,side,round(entry,8),round(sl,8),round(tp,8)],separators=(",",":"))
            sid=__import__("hashlib").sha256(identity.encode()).hexdigest()[:32]
            ttl=90 if mode=="scalp" else 172800 if mode=="swing" else 604800
            payload={"source":"elia_quant","symbol":symbol,"mode":mode,"side":side,
                     "entry":entry,"sl":sl,"tp":tp,"motor_id":motor,"risk_multiplier":risk_multiplier}
            cursor=c.execute(
                "INSERT OR IGNORE INTO signals(id,source,symbol,mode,side,entry,sl,tp,risk_multiplier,created,expires,status,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid,"elia_quant",symbol,mode,side,entry,sl,tp,risk_multiplier,now,now+ttl,"queued",json.dumps(payload))
            )
            queued+=max(0,cursor.rowcount)
        c.commit()
        return {"state":"READY","queued":queued,"skipped":skipped}
    finally:
        c.close()

@router.get("/health")
def health():
    c=_db()
    try:
        c.execute("SELECT 1")
        return {"ok":True,"component":"elia-mt4-bridge"}
    finally:c.close()
