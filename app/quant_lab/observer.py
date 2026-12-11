"""OBSERVER feedback ledger for ELIA QUANT.

Every directional candidate is recorded, including WATCHLIST/REJECTED decisions.
Counterfactual outcomes are marked from read-only bid/ask quotes. Calibration is
research-only; this module never calculates executable size or sends orders.
"""
from __future__ import annotations
import json, math, os, sqlite3, time, hashlib
from pathlib import Path
from typing import Any

_CYCLE_TTL_MINUTES = {"SCALP": 90, "SWING": 2880, "MULTI_DAY": 10080, "REVERSAL": 240}
_TF_MS = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}

def _db_path(path: str | None = None) -> str:
    return path or os.environ.get("ELIA_QUANT_SIGNAL_DB", "/data/elia_quant_signal_history.sqlite3")

def _connect(path: str | None = None):
    db=_db_path(path)
    if db != ":memory:": Path(db).parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(db); con.row_factory=sqlite3.Row
    con.executescript("""
    CREATE TABLE IF NOT EXISTS observer_candidates(
      candidate_id TEXT PRIMARY KEY, scan_signature TEXT NOT NULL, created_ms INTEGER NOT NULL,
      symbol TEXT NOT NULL, cycle TEXT NOT NULL, engine TEXT NOT NULL, direction TEXT NOT NULL,
      entry REAL NOT NULL, stop_loss REAL, take_profits_json TEXT NOT NULL,
      decision TEXT NOT NULL, reason_codes_json TEXT NOT NULL, uncertainty REAL,
      regime TEXT, beta REAL, score REAL, engines_available_json TEXT NOT NULL,
      outcome TEXT, outcome_price REAL, outcome_at_ms INTEGER, mfe_pips REAL NOT NULL DEFAULT 0,
      mae_pips REAL NOT NULL DEFAULT 0, elapsed_minutes INTEGER, last_mark_price REAL,
      expiry_ms INTEGER NOT NULL, raw_json TEXT NOT NULL,
      UNIQUE(scan_signature,symbol,candidate_id));
    CREATE INDEX IF NOT EXISTS idx_observer_status ON observer_candidates(outcome,decision,created_ms);
    CREATE INDEX IF NOT EXISTS idx_observer_engine ON observer_candidates(engine,cycle,decision);
    CREATE TABLE IF NOT EXISTS observer_calibrator(
      engine TEXT PRIMARY KEY, intercept REAL NOT NULL, slope REAL NOT NULL,
      sample_count INTEGER NOT NULL, brier REAL, fitted_ms INTEGER NOT NULL);
    """)
    con.commit()
    return con

def record_candidates(analysis: dict[str,Any], scan_signature: str, path: str|None=None) -> dict[str,Any]:
    meta=analysis.get("meta_governance") or {}
    decisions=meta.get("decisions") if isinstance(meta,dict) else []
    if not isinstance(decisions,list): decisions=[]
    now=int(time.time()*1000); inserted=0
    con=_connect(path)
    try:
        for i,d in enumerate(decisions):
            if not isinstance(d,dict): continue
            symbol=str(d.get("symbol") or "").upper()
            direction=str(d.get("direction") or "").upper()
            try:
                entry=float(d.get("entry")); stop=float(d["stop_loss"]) if d.get("stop_loss") is not None else None
                if symbol not in ("EURUSD","GBPUSD","USDJPY") or direction not in ("BUY","SELL") or not math.isfinite(entry) or entry<=0: continue
                targets=[float(x) for x in (d.get("take_profits") or [])]
                if any(not math.isfinite(x) or x<=0 for x in targets): continue
            except (TypeError,ValueError,OverflowError): continue
            engine=str(d.get("motor_id") or d.get("engine") or "UNKNOWN")
            cycle=str(d.get("cycle") or "UNKNOWN").upper()
            ident=hashlib.sha256(f"{scan_signature}|{symbol}|{i}|{engine}|{direction}|{entry:.8f}".encode()).hexdigest()[:32]
            ttl=max(1,min(10080,int(d.get("expires_minutes") or _CYCLE_TTL_MINUTES.get(cycle, 1440))))
            # Counterfactual candidates retain the same cycle-aligned horizon as accepted ones.
            def finite(v):
                try:
                    x=float(v); return x if math.isfinite(x) else None
                except (TypeError,ValueError,OverflowError): return None
            raw={"candidate_index":d.get("candidate_index",i),"thesis_id":d.get("thesis_id"),
                 "risk_budget_multiplier":d.get("risk_budget_multiplier"),"vetoed":d.get("vetoed",False)}
            cur=con.execute("""INSERT OR IGNORE INTO observer_candidates
              (candidate_id,scan_signature,created_ms,symbol,cycle,engine,direction,entry,stop_loss,
               take_profits_json,decision,reason_codes_json,uncertainty,regime,beta,score,
               engines_available_json,mfe_pips,mae_pips,expiry_ms,raw_json)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (ident,str(scan_signature),int(d.get("created_ms") or now),symbol,cycle,engine,direction,
               entry,stop,json.dumps(targets),str(d.get("decision") or "REVIEW").upper(),
               json.dumps(d.get("reason_codes") or []),finite(d.get("uncertainty")),
               d.get("regime"),finite(d.get("beta")),finite(d.get("score")),
               json.dumps(d.get("engines_available") or {}),0.,0.,
               int(d.get("created_ms") or now)+ttl*60000,json.dumps(raw)))
            inserted+=max(0,cur.rowcount)
        con.commit()
    finally: con.close()
    return {"recorded":inserted,"candidates_seen":len(decisions),"execution_enabled":False}

def _mark_price(snapshot:dict[str,Any],symbol:str,direction:str):
    try:
        q=(snapshot.get("quotes") or {}).get(symbol) or {}
        p=float(q["bid"] if direction=="BUY" else q["ask"])
        return p if math.isfinite(p) and p>0 else None
    except (TypeError,ValueError,KeyError,OverflowError): return None

def _bar_timestamp(row:dict[str,Any])->int|None:
    value=row.get("ts") or row.get("timestamp") or row.get("time")
    try:
        if isinstance(value,str) and not value.strip().isdigit():
            from datetime import datetime
            parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
            if parsed.tzinfo is None:return None
            return int(parsed.timestamp()*1000)
        number=int(float(value))
        return number*1000 if number<10_000_000_000 else number
    except (TypeError,ValueError,OverflowError,OSError):return None

def _counterfactual_bars(snapshot:dict[str,Any],symbol:str,cycle:str,created_ms:int,now_ms:int)->list[dict[str,float]]:
    root=((snapshot.get("bars") or {}).get(symbol) or {})
    preferred={"SCALP":["M5","M15","H1"],"SWING":["H1","M15","H4"],
               "MULTI_DAY":["H4","H1","D1","M15"]}.get(str(cycle).upper(),["M15","H1","H4","D1"])
    for tf in preferred:
        rows=root.get(tf)
        duration=_TF_MS.get(tf)
        if not isinstance(rows,list) or duration is None:continue
        clean=[]
        for row in rows:
            # Only explicitly completed candles whose close time is at/before now
            # are valid; missing completion metadata is not evidence of closure.
            if not isinstance(row,dict) or row.get("complete") is not True:continue
            ts=_bar_timestamp(row)
            if ts is None or ts<created_ms or ts+duration>now_ms:continue
            try:
                o,h,l,cl=(float(row[k]) for k in ("open","high","low","close"))
                if not all(math.isfinite(x) and x>0 for x in (o,h,l,cl)):continue
                if l>min(o,cl) or h<max(o,cl):continue
                clean.append({"ts":ts,"open":o,"high":h,"low":l,"close":cl})
            except (KeyError,TypeError,ValueError,OverflowError):continue
        if clean:return sorted(clean,key=lambda x:x["ts"])
    return []

def update_counterfactuals(snapshot:dict[str,Any],path:str|None=None,
                         max_age_hours:int=168)->dict[str,Any]:
    """Resolve rejected and accepted candidates from post-creation OHLC ranges.

    When stop and target occur in the same candle, SL wins conservatively.
    Fresh executable-side quotes are used only when no post-entry candle exists.
    """
    now=int(snapshot.get("now_ms") or time.time()*1000)
    con=_connect(path);resolved=0;marked=0;by_source={"OHLC_CANDLE_RANGE":0,"LIVE_EXIT_SIDE_QUOTE":0,"EXPIRY_WITHOUT_PRICE":0,"MAX_AGE_EXPIRED":0}
    try:
        rows=con.execute("SELECT * FROM observer_candidates WHERE outcome IS NULL").fetchall()
        for r in rows:
            symbol=str(r["symbol"]);direction=str(r["direction"]).upper()
            pip=.01 if symbol=="USDJPY" else .0001
            entry=float(r["entry"]);stop=float(r["stop_loss"]) if r["stop_loss"] is not None else None
            try:targets=[float(x) for x in json.loads(r["take_profits_json"])]
            except (TypeError,ValueError):targets=[]
            mfe=float(r["mfe_pips"] or 0);mae=float(r["mae_pips"] or 0)
            outcome=None;outcome_price=None;mark_price=None;source=None
            bars=_counterfactual_bars(snapshot,symbol,str(r["cycle"]),int(r["created_ms"]),now)
            if bars:
                source="OHLC_CANDLE_RANGE"
                for bar in bars:
                    fav=((bar["high"]-entry)/pip if direction=="BUY" else (entry-bar["low"])/pip)
                    adv=((entry-bar["low"])/pip if direction=="BUY" else (bar["high"]-entry)/pip)
                    mfe=max(mfe,fav,0.);mae=max(mae,adv,0.)
                    stop_hit=stop is not None and (bar["low"]<=stop if direction=="BUY" else bar["high"]>=stop)
                    hit=[i+1 for i,t in enumerate(targets) if (bar["high"]>=t if direction=="BUY" else bar["low"]<=t)]
                    if stop_hit:
                        outcome="SL";outcome_price=stop;mark_price=bar["close"];break
                    if hit:
                        index=max(hit);outcome=f"TP{index}";outcome_price=targets[index-1];mark_price=bar["close"];break
                if bars:
                    mark_price=mark_price if mark_price is not None else bars[-1]["close"]
            if outcome is None and not bars:
                mark_price=_mark_price(snapshot,symbol,direction)
                if mark_price is not None:
                    source="LIVE_EXIT_SIDE_QUOTE"
                    favorable=(mark_price-entry)/pip*(1 if direction=="BUY" else -1)
                    adverse=-favorable
                    mfe=max(mfe,favorable,0.);mae=max(mae,adverse,0.)
                    stop_hit=stop is not None and (mark_price<=stop if direction=="BUY" else mark_price>=stop)
                    hit=[i+1 for i,t in enumerate(targets) if (mark_price>=t if direction=="BUY" else mark_price<=t)]
                    if stop_hit:
                        outcome="SL";outcome_price=stop
                    elif hit:
                        index=max(hit);outcome=f"TP{index}";outcome_price=targets[index-1]
            age_ms = max(0, now - int(r["created_ms"]))
            if outcome is None and now >= int(r["expiry_ms"]):
                outcome = "TIMEOUT"
                outcome_price = mark_price
                source = source or "EXPIRY_WITHOUT_PRICE"
            elif outcome is None and age_ms >= max(1, int(max_age_hours)) * 60 * 60_000:
                # Stale rejected/watchlist candidates must not remain pending forever.
                # This is counterfactual expiry, never a live-trade close.
                outcome = "EXPIRED"
                outcome_price = mark_price
                source = source or "MAX_AGE_EXPIRED"
            try:raw=json.loads(r["raw_json"])
            except (TypeError,ValueError):raw={}
            raw["counterfactual_source"]=source or "WAITING_FOR_POST_ENTRY_MARK"
            if outcome:
                raw["counterfactual_resolution"]={"outcome":outcome,"price":outcome_price,
                    "source":source,"same_bar_stop_priority":True}
                con.execute("""UPDATE observer_candidates SET outcome=?,outcome_price=?,outcome_at_ms=?,
                  mfe_pips=?,mae_pips=?,elapsed_minutes=?,last_mark_price=?,raw_json=? WHERE candidate_id=?""",
                  (outcome,outcome_price,now,mfe,mae,max(0,int((now-r["created_ms"])/60000)),
                   mark_price,json.dumps(raw,ensure_ascii=False),r["candidate_id"]))
                resolved+=1;by_source[source]+=1
            else:
                con.execute("""UPDATE observer_candidates SET mfe_pips=?,mae_pips=?,last_mark_price=?,raw_json=?
                  WHERE candidate_id=?""",(mfe,mae,mark_price,json.dumps(raw,ensure_ascii=False),r["candidate_id"]))
                marked+=1
        con.commit()
    finally:con.close()
    return {"resolved":resolved,"marked":marked,"resolved_by_source":by_source,
            "execution_enabled":False,"counterfactual_only":True}

def _fit_platt(rows:list[tuple[float,int]])->tuple[float,float,float]|None:
    if len(rows)<80 or len({y for _,y in rows})<2:return None
    xs=[x for x,_ in rows]; mean=sum(xs)/len(xs); sd=math.sqrt(sum((x-mean)**2 for x in xs)/len(xs))
    if sd<1e-12:return None
    norm=[((x-mean)/sd,y) for x,y in rows]; a=0.; b=0.
    for _ in range(60):
        g0=g1=h00=h01=h11=0.
        for x,y in norm:
            z=max(-30.,min(30.,a+b*x)); p=1/(1+math.exp(-z)); w=max(1e-8,p*(1-p))
            g0+=p-y;g1+=(p-y)*x;h00+=w;h01+=w*x;h11+=w*x*x
        det=h00*h11-h01*h01
        if det<=1e-12:return None
        da=(h11*g0-h01*g1)/det; db=(h00*g1-h01*g0)/det
        a-=da;b-=db
        if abs(da)+abs(db)<1e-7:break
    brier=sum((1/(1+math.exp(-max(-30.,min(30.,a+b*x))))-y)**2 for x,y in norm)/len(norm)
    # Convert normalized-score parameters back to raw score scale.
    return a-b*mean/sd,b/sd,brier

def recalibrate(path:str|None=None)->dict[str,Any]:
    con=_connect(path)
    try:
        engines=con.execute("SELECT DISTINCT engine FROM observer_candidates WHERE outcome IN ('TP1','TP2','TP3','SL') AND score IS NOT NULL").fetchall()
        results=[]
        for item in engines:
            engine=str(item['engine'])
            rows=con.execute("SELECT score,CASE WHEN outcome IN ('TP1','TP2','TP3') THEN 1 ELSE 0 END,created_ms FROM observer_candidates WHERE engine=? AND outcome IN ('TP1','TP2','TP3','SL') AND score IS NOT NULL ORDER BY created_ms ASC",(engine,)).fetchall()
            values=[(float(r[0]),int(r[1]),int(r[2])) for r in rows if math.isfinite(float(r[0]))]
            if len(values)<100:
                results.append({'engine':engine,'state':'NOT_CALIBRATED','samples':len(values),'minimum_samples':100})
                continue
            split=max(80,int(len(values)*0.8))
            train=[(x,y) for x,y,_ in values[:split]]
            holdout=[(x,y) for x,y,_ in values[split:]]
            fit=_fit_platt(train)
            if fit is None or len(holdout)<20 or len({y for _,y in holdout})<2:
                results.append({'engine':engine,'state':'NOT_CALIBRATED','samples':len(values),'minimum_samples':100,'reason':'INSUFFICIENT_CLASS_DIVERSITY_IN_TIME_HOLDOUT'})
                continue
            intercept,slope,_train_brier=fit
            brier=sum((1/(1+math.exp(-max(-30.,min(30.,intercept+slope*x))))-y)**2 for x,y in holdout)/len(holdout)
            now=int(time.time()*1000)
            con.execute("INSERT INTO observer_calibrator(engine,intercept,slope,sample_count,brier,fitted_ms) VALUES(?,?,?,?,?,?) ON CONFLICT(engine) DO UPDATE SET intercept=excluded.intercept,slope=excluded.slope,sample_count=excluded.sample_count,brier=excluded.brier,fitted_ms=excluded.fitted_ms",(engine,intercept,slope,len(values),brier,now))
            results.append({'engine':engine,'state':'CALIBRATED_MONITORING_ONLY','samples':len(values),'training_samples':len(train),'holdout_samples':len(holdout),'holdout_brier':round(brier,5),'fitted_ms':now})
        con.commit()
        return {'state':'CALIBRATION_UPDATED' if any(x['state']=='CALIBRATED_MONITORING_ONLY' for x in results) else 'COLLECTING','engines':results,'execution_enabled':False}
    finally: con.close()
def _wilson_ci(wins:int,n:int,z:float=1.96)->tuple[float,float]:
    if n<=0:return (0.0,1.0)
    p=wins/n;denom=1+z*z/n
    center=(p+z*z/(2*n))/denom
    margin=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/denom
    return (max(0.0,center-margin),min(1.0,center+margin))


def observer_report(path:str|None=None)->dict[str,Any]:
    con=_connect(path)
    try:
        rows=con.execute("""SELECT decision,outcome,COUNT(*) n,AVG(mfe_pips) mfe,AVG(mae_pips) mae,
          AVG(elapsed_minutes) elapsed FROM observer_candidates GROUP BY decision,outcome""").fetchall()
        totals=con.execute("SELECT COUNT(*),SUM(outcome IS NOT NULL) FROM observer_candidates").fetchone()
        cal=con.execute("SELECT engine,intercept,slope,sample_count,brier,fitted_ms FROM observer_calibrator ORDER BY engine").fetchall()
        engines=con.execute("""SELECT engine,cycle,decision,COUNT(*) n,
          SUM(outcome IN ('TP1','TP2','TP3')) wins,SUM(outcome='SL') losses,
          SUM(outcome='TIMEOUT') timeouts,SUM(outcome='EXPIRED') expired,
          AVG(mfe_pips) mfe,AVG(mae_pips) mae
          FROM observer_candidates GROUP BY engine,cycle,decision ORDER BY engine,cycle,decision""").fetchall()
        recent=con.execute("""SELECT candidate_id,created_ms,symbol,cycle,engine,direction,entry,decision,
          reason_codes_json,score,outcome FROM observer_candidates ORDER BY created_ms DESC LIMIT 50""").fetchall()
        # Include every candidate carrying a reason code, even if later accepted;
        # this measures the counterfactual quality of the reason, not just its label.
        veto_rows=con.execute("""SELECT reason_codes_json,outcome,mfe_pips,mae_pips,decision
          FROM observer_candidates""").fetchall()
    finally:con.close()
    groups=[]
    for r in rows:
        n=int(r["n"]);groups.append({"decision":r["decision"],"outcome":r["outcome"],"count":n,
          "avg_mfe_pips":round(r["mfe"],2) if r["mfe"] is not None else None,
          "avg_mae_pips":round(r["mae"],2) if r["mae"] is not None else None,
          "avg_minutes":round(r["elapsed"],1) if r["elapsed"] is not None else None})
    by_engine=[{"engine":r["engine"],"cycle":r["cycle"],"decision":r["decision"],"count":r["n"],
      "tp_first":r["wins"] or 0,"sl_first":r["losses"] or 0,"timeouts":r["timeouts"] or 0,
      "expired":r["expired"] or 0,
      "avg_mfe_pips":round(r["mfe"],2) if r["mfe"] is not None else None,
      "avg_mae_pips":round(r["mae"],2) if r["mae"] is not None else None} for r in engines]
    calibration={"state":"CALIBRATED_MONITORING_ONLY" if cal else "NOT_CALIBRATED",
      "minimum_samples_per_engine":100,"evaluation":"CHRONOLOGICAL_80_20_HOLDOUT",
      "by_engine":[{"engine":r["engine"],"samples":r["sample_count"],
      "holdout_brier":r["brier"],"fitted_ms":r["fitted_ms"]} for r in cal],"execution_enabled":False}
    veto_map={}
    for row in veto_rows:
        try:reasons=json.loads(row["reason_codes_json"])
        except (TypeError,ValueError):reasons=[]
        for reason in set(str(x) for x in reasons if x):
            item=veto_map.setdefault(reason,{"reason":reason,"candidates":0,"blocked_candidates":0,
                "tp_first":0,"sl_first":0,"timeouts":0,"expired":0,"pending":0,
                "mfe_sum":0.0,"mae_sum":0.0})
            item["candidates"]+=1
            if str(row["decision"]).upper() in ("REJECTED","BLOCKED","WATCHLIST","REVIEW"):
                item["blocked_candidates"]+=1
            outcome=str(row["outcome"] or "").upper()
            if outcome in ("TP1","TP2","TP3"):item["tp_first"]+=1
            elif outcome=="SL":item["sl_first"]+=1
            elif outcome=="TIMEOUT":item["timeouts"]+=1
            elif outcome in ("EXPIRED","CANCELLED"):item["expired"]+=1
            else:item["pending"]+=1
            item["mfe_sum"]+=float(row["mfe_pips"] or 0)
            item["mae_sum"]+=float(row["mae_pips"] or 0)
    veto_effectiveness=[]
    for item in veto_map.values():
        n=max(1,item["candidates"]);resolved=item["tp_first"]+item["sl_first"]
        wr=item["tp_first"]/resolved if resolved else None
        lo,hi=_wilson_ci(item["tp_first"],resolved)
        if resolved>=20 and wr is not None and wr>0.55 and lo>0.45:
            recommendation="REVIEW_SOFTEN"
        elif resolved>=20 and wr is not None and wr<0.40 and hi<0.55:
            recommendation="KEEP_FILTER"
        else:
            recommendation="INSUFFICIENT_EVIDENCE"
        veto_effectiveness.append({
            "reason":item["reason"],"candidates":item["candidates"],
            "blocked_candidates":item["blocked_candidates"],"resolved":resolved,
            "tp_first":item["tp_first"],"sl_first":item["sl_first"],
            "timeouts":item["timeouts"],"expired":item["expired"],"pending":item["pending"],
            "tp_first_rate_pct":round(100*wr,1) if wr is not None else None,
            "wilson_ci_95":[round(lo,3),round(hi,3)] if resolved else None,
            "recommendation":recommendation,
            "avg_mfe_pips":round(item["mfe_sum"]/n,2),
            "avg_mae_pips":round(item["mae_sum"]/n,2),
        })
    veto_effectiveness.sort(key=lambda x:x["candidates"],reverse=True)
    calibrators={r["engine"]:(float(r["intercept"]),float(r["slope"])) for r in cal}
    recent_items=[]
    for r in recent:
        params=calibrators.get(r["engine"]);probability=None
        if params is not None and r["score"] is not None:
            z=max(-30.,min(30.,params[0]+params[1]*float(r["score"])))
            probability=round(1/(1+math.exp(-z)),4)
        try:reason_codes=json.loads(r["reason_codes_json"])
        except (TypeError,ValueError):reason_codes=[]
        recent_items.append({"candidate_id":r["candidate_id"],"created_ms":r["created_ms"],
          "symbol":r["symbol"],"cycle":r["cycle"],"engine":r["engine"],"direction":r["direction"],
          "entry":r["entry"],"decision":r["decision"],"reason_codes":reason_codes,
          "score":r["score"],"outcome":r["outcome"],"calibrated_p_win":probability})
    return {"state":"READY" if totals[0] else "COLLECTING","candidate_count":totals[0],
      "resolved_count":totals[1] or 0,"unresolved_count":totals[0]-(totals[1] or 0),
      "outcomes_by_decision":groups,"engine_breakdown":by_engine,"veto_effectiveness":veto_effectiveness,
      "calibrator":calibration,"recent_candidates":recent_items,
      "counterfactual_policy":"POST_ENTRY_CLOSED_OHLC_AND_EXECUTABLE_SIDE_QUOTES; SL_WINS_IF_BARRIERS_SHARE_A_CANDLE",
      "deduplication_policy":"ONE_CANDIDATE_ID_PER_SCAN_SIGNATURE_SYMBOL_INDEX_ENGINE_DIRECTION_ENTRY",
      "sizing_enabled":False,"execution_enabled":False}


def feedback_for_engine(engine:str, score:Any=None, path:str|None=None)->dict[str,Any]:
    """Read prior engine outcomes and calibrated p(win) for Meta-Controller annotation."""
    db=_db_path(path)
    if db != ":memory:" and not Path(db).is_file():
        return {"engine":str(engine),"calibrated_p_win":None,"calibration_state":"NOT_CALIBRATED",
          "calibration_samples":0,"historical_outcomes_by_decision":[],
          "historical_veto_effectiveness":[],"meta_review_flags":[],
          "policy":"WAITING_FOR_OBSERVER_HISTORY; HUMAN_REVIEW_REQUIRED_FOR_POLICY_CHANGES",
          "execution_enabled":False}
    con=_connect(path)
    try:
        cal=con.execute("SELECT intercept,slope,sample_count,brier FROM observer_calibrator WHERE engine=?",(str(engine),)).fetchone()
        rows=con.execute("""SELECT decision,COUNT(*) n,
          SUM(outcome IN ('TP1','TP2','TP3')) wins,SUM(outcome='SL') losses,
          SUM(outcome='TIMEOUT') timeouts FROM observer_candidates
          WHERE engine=? GROUP BY decision""",(str(engine),)).fetchall()
        veto_rows=con.execute("""SELECT reason_codes_json,outcome FROM observer_candidates
          WHERE engine=?""",(str(engine),)).fetchall()
    finally: con.close()
    by_decision=[{"decision":r["decision"],"resolved_tp_first":r["wins"] or 0,
      "resolved_sl_first":r["losses"] or 0,"timeouts":r["timeouts"] or 0,
      "total":r["n"]} for r in rows]
    veto_feedback={}
    for row in veto_rows:
        try: reasons=json.loads(row["reason_codes_json"])
        except (TypeError,ValueError): reasons=[]
        for reason in reasons:
            item=veto_feedback.setdefault(str(reason),{"reason":str(reason),"candidates":0,"tp_first":0,"sl_first":0})
            item["candidates"]+=1
            if row["outcome"] in ("TP1","TP2","TP3"): item["tp_first"]+=1
            elif row["outcome"]=="SL": item["sl_first"]+=1
    probability=None
    try:
        value=float(score)
        if cal is not None and math.isfinite(value):
            z=max(-30.,min(30.,float(cal["intercept"])+float(cal["slope"])*value))
            probability=round(1/(1+math.exp(-z)),4)
    except (TypeError,ValueError,OverflowError): pass
    veto_rows=list(veto_feedback.values())
    review_flags=[]
    for item in veto_rows:
        resolved=int(item["tp_first"])+int(item["sl_first"])
        if resolved<20:continue
        tp_rate=float(item["tp_first"])/resolved
        if tp_rate>=0.55:
            review_flags.append({"reason":item["reason"],"flag":"VETO_MAY_BE_TOO_STRICT",
                                 "resolved":resolved,"counterfactual_tp_rate":round(tp_rate,3)})
        elif 1.0-tp_rate>=0.70:
            review_flags.append({"reason":item["reason"],"flag":"VETO_SUPPORTED_BY_OUTCOMES",
                                 "resolved":resolved,"counterfactual_sl_rate":round(1.0-tp_rate,3)})
    return {"engine":str(engine),"calibrated_p_win":probability,
      "calibration_state":"CALIBRATED_MONITORING_ONLY" if cal is not None else "NOT_CALIBRATED",
      "calibration_samples":int(cal["sample_count"]) if cal is not None else 0,
      "brier":cal["brier"] if cal is not None else None,
      "historical_outcomes_by_decision":by_decision,
      "historical_veto_effectiveness":veto_rows,
      "meta_review_flags":review_flags,
      "policy":"OBSERVER_FEEDBACK_ATTACHED_TO_META_DECISIONS; HUMAN_REVIEW_REQUIRED_FOR_POLICY_CHANGES",
      "execution_enabled":False}
