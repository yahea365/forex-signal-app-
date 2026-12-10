"""ELIA QUANT operational Exit Committee — explicit signal-management actions.

This committee produces live alerts and ledger stop updates for ELIA QUANT signal
records. It never submits broker orders; users retain control of any real position.
"""
from __future__ import annotations
import math
from typing import Any

def _num(v: Any) -> float | None:
    try:
        x=float(v)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError,OverflowError):
        return None

def _bars(rows: Any) -> list[dict[str,float]]:
    out=[]
    for r in rows if isinstance(rows,list) else []:
        if not isinstance(r,dict): continue
        try: o,h,l,c=(float(r[k]) for k in ("open","high","low","close"))
        except (KeyError,TypeError,ValueError,OverflowError): continue
        if all(math.isfinite(x) and x>0 for x in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h:
            out.append({"open":o,"high":h,"low":l,"close":c})
    return out

def hurst_rs(prices: list[float], window: int=50) -> float|None:
    p=[float(x) for x in prices[-(window+1):] if _num(x) is not None and float(x)>0]
    r=[math.log(p[i]/p[i-1]) for i in range(1,len(p))]
    if len(r)<40: return None
    points=[]
    for n in (8,12,16,24,32,40):
        if n>len(r): continue
        ratios=[]
        for start in range(0,len(r)-n+1,n):
            chunk=r[start:start+n]; mean=sum(chunk)/n; run=0.; path=[]
            for x in chunk: run+=x-mean; path.append(run)
            sd=math.sqrt(sum((x-mean)**2 for x in chunk)/n)
            if sd>1e-12: ratios.append((max(path)-min(path))/sd)
        if ratios:
            rs=sum(ratios)/len(ratios)
            if rs>0: points.append((math.log(n),math.log(rs)))
    if len(points)<3: return None
    mx=sum(x for x,_ in points)/len(points); my=sum(y for _,y in points)/len(points)
    den=sum((x-mx)**2 for x,_ in points)
    if den<=1e-12: return None
    return max(0.,min(1.,sum((x-mx)*(y-my) for x,y in points)/den))

def ou_zscore(prices: list[float], window: int=100) -> tuple[float|None,float|None]:
    p=[float(x) for x in prices[-window:] if _num(x) is not None and float(x)>0]
    if len(p)<60: return None,None
    logs=[math.log(x) for x in p]; center=sum(logs)/len(logs); x=[v-center for v in logs]
    lag,cur=x[:-1],x[1:]; mx=sum(lag)/len(lag); my=sum(cur)/len(cur)
    den=sum((v-mx)**2 for v in lag)
    if den<=1e-12: return None,None
    phi=sum((a-mx)*(b-my) for a,b in zip(lag,cur))/den
    intercept=my-phi*mx
    if not 0.<phi<.9999: return None,None
    residual=[b-(intercept+phi*a) for a,b in zip(lag,cur)]
    innovation=math.sqrt(sum(v*v for v in residual)/max(1,len(residual)-2))
    sigma=innovation/math.sqrt(max(1e-12,1-phi*phi))
    if sigma<=1e-12: return None,None
    z=(x[-1]-intercept/(1-phi))/sigma; half=math.log(2)/(-math.log(phi))
    if not math.isfinite(z) or not math.isfinite(half): return None,None
    return z,half

def _rsi(v:list[float],period:int=14)->list[float|None]:
    out=[None]*len(v)
    if len(v)<=period:return out
    gain=loss=0.
    for i in range(1,period+1):
        d=v[i]-v[i-1];gain+=max(0.,d);loss+=max(0.,-d)
    ag,al=gain/period,loss/period
    out[period]=100. if al<=1e-12 else 100.-100./(1.+ag/al)
    for i in range(period+1,len(v)):
        d=v[i]-v[i-1];ag=(ag*(period-1)+max(0.,d))/period;al=(al*(period-1)+max(0.,-d))/period
        out[i]=100. if al<=1e-12 else 100.-100./(1.+ag/al)
    return out

def _pivots(v:list[float],kind:str)->list[int]:
    out=[]
    for i in range(2,len(v)-2):
        s=v[i-2:i+3]
        if kind=="low" and v[i]==min(s) and s.count(v[i])==1:out.append(i)
        if kind=="high" and v[i]==max(s) and s.count(v[i])==1:out.append(i)
    return out

def divergence(rows:list[dict[str,float]],direction:str)->bool:
    if len(rows)<30:return False
    closes=[r["close"] for r in rows];osc=_rsi(closes)
    if direction=="SELL":
        piv=_pivots([r["low"] for r in rows],"low")
        if len(piv)<2:return False
        a,b=piv[-2:];return osc[a] is not None and osc[b] is not None and rows[b]["low"]<rows[a]["low"] and osc[b]>osc[a]
    piv=_pivots([r["high"] for r in rows],"high")
    if len(piv)<2:return False
    a,b=piv[-2:];return osc[a] is not None and osc[b] is not None and rows[b]["high"]>rows[a]["high"] and osc[b]<osc[a]

def _atr(rows:list[dict[str,float]],period:int=22)->float|None:
    if len(rows)<period+1:return None
    tr=[]
    for p,c in zip(rows[-period-1:-1],rows[-period:]):
        tr.append(max(c["high"]-c["low"],abs(c["high"]-p["close"]),abs(c["low"]-p["close"])))
    return sum(tr)/len(tr) if tr else None

def _news_soon(news:Any,now_ms:int|None)->bool:
    if not isinstance(news,dict):return False
    for e in news.get("events") or []:
        if not isinstance(e,dict):continue
        impact=str(e.get("impact") or e.get("importance") or e.get("impact_level") or "").upper()
        if impact not in ("HIGH","HIGH IMPACT","3","RED"):continue
        raw_ts=e.get("event_ts") or e.get("release_ts") or e.get("ts") or e.get("timestamp_ms") or e.get("timestamp") or e.get("datetime") or e.get("time")
        ts=_num(raw_ts)
        if ts is None and isinstance(raw_ts,str):
            try:
                from datetime import datetime
                parsed=datetime.fromisoformat(raw_ts.replace("Z","+00:00"))
                if parsed.tzinfo is not None:ts=parsed.timestamp()*1000
            except (ValueError,TypeError,OverflowError):pass
        if ts is None:continue
        if ts<10_000_000_000:ts*=1000
        if now_ms and 0<=ts-now_ms<=4*60*60*1000:return True
    return False

def evaluate_exit_committee(bars_by_tf:dict[str,Any],direction:str,current_stop:float|None=None,news:Any=None,now_ms:int|None=None)->dict[str,Any]:
    direction=str(direction or "").upper()
    if direction not in ("BUY","SELL"):
        return {"version":"elia-exit-committee-v2","state":"INVALID_DIRECTION",
                "action":"NO_ACTION","execution_enabled":False,"broker_order_sent":False}
    b={tf:_bars((bars_by_tf or {}).get(tf)) for tf in ("M15","H1","H4")}
    h=hurst_rs([x["close"] for x in b["H1"]],50)
    z,half=ou_zscore([x["close"] for x in b["H1"]],100)
    div_tfs=[tf for tf in ("M15","H1","H4") if divergence(b[tf],direction)]
    hs=2 if h is not None and h<.40 else 1 if h is not None and h<.50 else 0
    adverse=(z is not None and (z< -2.5 if direction=="SELL" else z>2.5))
    adverse2=(z is not None and (z< -2.0 if direction=="SELL" else z>2.0))
    os=2 if adverse and half is not None and half<30 else 1 if adverse2 else 0
    ds=2 if len(div_tfs)>=3 else 1 if len(div_tfs)>=2 else 0
    score=hs+os+ds
    families=sum(v>0 for v in (hs,os,ds))
    news_priority=_news_soon(news,now_ms)
    mult=1.5 if news_priority else 3.0
    h4=b["H4"]
    atr=_atr(h4,22)
    candidate=None
    if atr is not None:
        candidate=(min(x["low"] for x in h4[-22:])+mult*atr if direction=="SELL"
                   else max(x["high"] for x in h4[-22:])-mult*atr)
        if current_stop is not None and _num(current_stop) is not None:
            # Protective stop is monotonic: never widen risk.
            candidate=min(candidate,float(current_stop)) if direction=="SELL" else max(candidate,float(current_stop))
    changed=candidate is not None and (current_stop is None or abs(candidate-float(current_stop))>1e-10)
    if score>=4 and families>=2:
        action="EXIT_NOW"
        reasons=["MULTI_FACTOR_REVERSAL_CONFIRMED"]
    elif score>=2:
        action="REDUCE_RISK_50"
        reasons=["MULTI_FACTOR_EXIT_PRESSURE"]
    elif hs==1 or os==1 or ds==1:
        action="TIGHTEN_STOP"
        reasons=["EARLY_REVERSAL_WARNING"]
    elif changed:
        action="TRAIL_STOP"
        reasons=["PROTECTIVE_CHANDELIER_UPDATE"]
    else:
        action="HOLD"
        reasons=[]
    labels={
        "EXIT_NOW":"خروج کامل از سیگنال؛ برگشت چندعاملی تأیید شده است.",
        "REDUCE_RISK_50":"کاهش ۵۰٪ ریسک/مواجهه؛ فشار برگشتی چندعاملی دیده می‌شود.",
        "TIGHTEN_STOP":"حد ضرر را نزدیک‌تر کن؛ هشدار اولیه برگشت فعال است.",
        "TRAIL_STOP":"حد ضرر محافظتی را به سطح جدید منتقل کن.",
        "HOLD":"شرایط فعلی خروج تأییدشده‌ای نشان نمی‌دهد.",
    }
    severity={"EXIT_NOW":"CRITICAL","REDUCE_RISK_50":"HIGH",
              "TIGHTEN_STOP":"WARNING","TRAIL_STOP":"INFO","HOLD":"NONE"}[action]
    return {
      "version":"elia-exit-committee-v2","state":action,"action":action,
      "action_label_fa":labels[action],"severity":severity,"score":score,"max_score":6,
      "reasons":reasons,"operator_action_required":action in ("EXIT_NOW","REDUCE_RISK_50","TIGHTEN_STOP","TRAIL_STOP"),
      "position_management_mode":"LIVE_SIGNAL_MANAGEMENT",
      "components":{
        "hurst":{"value":round(h,4) if h is not None else None,"score":hs,"window":50,"timeframe":"H1","status":"READY" if h is not None else "INSUFFICIENT_HISTORY"},
        "ou":{"z_score":round(z,4) if z is not None else None,"half_life_bars":round(half,2) if half is not None else None,"score":os,"window":100,"timeframe":"H1","status":"READY" if z is not None else "NOT_STATIONARY_OR_INSUFFICIENT"},
        "divergence":{"timeframes":div_tfs,"confirmed_timeframes":len(div_tfs),"score":ds,"status":"CONFIRMED" if div_tfs else "NONE"},
        "atr_chandelier":{"candidate_stop":round(candidate,6) if candidate is not None else None,"current_stop":current_stop,"multiplier":mult,"atr":round(atr,6) if atr is not None else None,"timeframe":"H4","window":22,"status":"READY" if atr is not None else "INSUFFICIENT_HISTORY"}
      },
      "news_priority":news_priority,
      "news_policy":"PROTECTIVE_EXIT_PRIORITY" if news_priority else "NORMAL",
      "execution_enabled":False,"broker_order_sent":False,
      "can_close_position":False,"can_change_position_size":False,
      "manual_execution_required":action in ("EXIT_NOW","REDUCE_RISK_50","TIGHTEN_STOP","TRAIL_STOP")
    }
