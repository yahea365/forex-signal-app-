"""Durable Workspace Agent signal history and TP/SL outcome ledger."""
from __future__ import annotations
import json, os, sqlite3, time
from pathlib import Path
from typing import Any

def _connect():
    path=os.environ.get("FX_APP_DB_PATH","/data/fx_app_history.sqlite3")
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=15); db.row_factory=sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS workspace_agent_signal_history(
      signal_id TEXT PRIMARY KEY,symbol TEXT NOT NULL,direction TEXT NOT NULL,
      generated_at_ms INTEGER NOT NULL,payload_json TEXT NOT NULL,review_json TEXT NOT NULL,
      updated_at_ms INTEGER NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_workspace_signal_history_time ON workspace_agent_signal_history(generated_at_ms DESC)")
    return db

def record_workspace_agent_signals(payload: dict[str,Any]) -> dict[str,int]:
    if not isinstance(payload,dict): raise ValueError("Invalid history payload")
    now=int(time.time()*1000); items=[]
    reviews={str(x.get("signal_id")):x for x in payload.get("signal_reviews",[]) if isinstance(x,dict) and x.get("signal_id")}
    for key in ("active_signals","protection_alerts"):
        values=payload.get(key,[])
        if isinstance(values,list): items.extend(dict(x) for x in values if isinstance(x,dict))
    cards=payload.get("cards",[])
    if isinstance(cards,list):
        for card in cards:
            if not isinstance(card,dict): continue
            facts=card.get("facts") if isinstance(card.get("facts"),dict) else {}
            candidate=facts.get("candidate") if isinstance(facts.get("candidate"),dict) else None
            if candidate and candidate.get("candidate_id"):
                items.append({"signal_id":candidate["candidate_id"],"symbol":card.get("symbol"),
                  "direction":candidate.get("direction"),"horizon":candidate.get("horizon") or card.get("card_type"),
                  "entry":candidate.get("entry"),"stop_loss":candidate.get("stop_loss"),
                  "take_profits":candidate.get("take_profits") or [],
                  "generated_at_ms":candidate.get("generated_at_ms") or payload.get("generated_at_ms"),
                  "card_type":card.get("card_type"),"evidence_state":"RESEARCH_ONLY","execution_enabled":False})
    # Outcome reviews also refresh older records even after a candidate leaves the current scan.
    for review in payload.get("signal_reviews",[]) if isinstance(payload.get("signal_reviews"),list) else []:
        if isinstance(review,dict) and review.get("signal_id"):
            items.append({**review,"signal_id":review["signal_id"],"review":review})
    db=_connect(); count=0
    try:
        for item in items:
            sid=str(item.get("signal_id") or item.get("event_id") or "").strip()
            symbol=str(item.get("symbol") or "").upper(); direction=str(item.get("direction") or "").upper()
            if not sid or symbol not in {"EURUSD","GBPUSD","USDJPY"} or direction not in {"BUY","SELL"}: continue
            old=db.execute("SELECT generated_at_ms,payload_json,review_json FROM workspace_agent_signal_history WHERE signal_id=?",(sid,)).fetchone()
            old_payload={}
            old_review={}
            if old:
                try: old_payload=json.loads(old["payload_json"])
                except Exception: old_payload={}
                try: old_review=json.loads(old["review_json"])
                except Exception: old_review={}
            item={**old_payload,**item}
            stamp=item.get("generated_at_ms") or item.get("created_ms") or (old["generated_at_ms"] if old else None) or item.get("signal_created_ms") or payload.get("generated_at_ms") or now
            try: stamp=int(stamp)
            except (TypeError,ValueError,OverflowError): stamp=now
            if stamp<10**12: stamp*=1000
            review=reviews.get(sid) or item.get("review") or old_review or {}
            db.execute("""INSERT INTO workspace_agent_signal_history VALUES(?,?,?,?,?,?,?)
              ON CONFLICT(signal_id) DO UPDATE SET payload_json=excluded.payload_json,
              review_json=excluded.review_json,updated_at_ms=excluded.updated_at_ms""",
              (sid,symbol,direction,stamp,json.dumps(item,ensure_ascii=False,separators=(",",":")),
               json.dumps(review if isinstance(review,dict) else {},ensure_ascii=False,separators=(",",":")),now))
            count+=1
        db.execute("DELETE FROM workspace_agent_signal_history WHERE signal_id NOT IN (SELECT signal_id FROM workspace_agent_signal_history ORDER BY generated_at_ms DESC LIMIT 1000)")
        db.commit()
    finally: db.close()
    return {"upserted":count}

def get_workspace_agent_signal_history(limit: int=100,symbol: str|None=None) -> dict[str,Any]:
    limit=max(1,min(300,int(limit))); db=_connect()
    try:
        rows=(db.execute("SELECT * FROM workspace_agent_signal_history WHERE symbol=? ORDER BY generated_at_ms DESC LIMIT ?",(symbol.upper(),limit)).fetchall()
              if symbol else db.execute("SELECT * FROM workspace_agent_signal_history ORDER BY generated_at_ms DESC LIMIT ?",(limit,)).fetchall())
        items=[]
        for row in rows:
            try: item=json.loads(row["payload_json"])
            except Exception: item={}
            try: review=json.loads(row["review_json"])
            except Exception: review={}
            items.append({**item,"signal_id":row["signal_id"],"symbol":row["symbol"],"direction":row["direction"],
              "generated_at_ms":row["generated_at_ms"],"review":review,
              "outcome_status":review.get("status","PENDING_REVIEW"),"execution_enabled":False})
        return {"state":"AVAILABLE" if items else "EMPTY","count":len(items),"items":items,"execution_enabled":False}
    finally: db.close()
