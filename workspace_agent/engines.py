"""Eight isolated research engines. Every output is RESEARCH_ONLY, never an order."""
from __future__ import annotations
from statistics import mean, pstdev
from math import sqrt

def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period: return None
    alpha=2/(period+1)
    value=mean(values[:period])
    for item in values[period:]: value=alpha*item+(1-alpha)*value
    return value

def _rsi(values: list[float], period: int=14) -> float | None:
    if len(values) <= period: return None
    changes=[values[i]-values[i-1] for i in range(1,len(values))]
    gains=[max(0.0,x) for x in changes[-period:]]
    losses=[max(0.0,-x) for x in changes[-period:]]
    avg_gain=mean(gains); avg_loss=mean(losses)
    if avg_loss == 0: return 100.0 if avg_gain else 50.0
    return 100-(100/(1+avg_gain/avg_loss))

def _result(engine_id: str, symbol: str, horizon: str, status: str, facts: dict) -> dict:
    return {"engine_id":engine_id,"symbol":symbol,"horizon":horizon,"status":status,
            "evidence_state":"RESEARCH_ONLY","decision":"OBSERVE_ONLY","facts":facts}

def _ar1_walk_forward(closes: list[float]) -> dict:
    returns=[closes[i]/closes[i-1]-1 for i in range(1,len(closes)) if closes[i-1]>0]
    if len(returns)<60:
        return {"status":"INSUFFICIENT_DATA","observations":len(returns),"model":"AR1_RESEARCH_BASELINE"}
    split=max(40,int(len(returns)*0.70))
    pairs=[(returns[i-1],returns[i]) for i in range(1,split)]
    xs=[p[0] for p in pairs]; ys=[p[1] for p in pairs]
    mx,my=mean(xs),mean(ys)
    variance=sum((x-mx)**2 for x in xs)
    beta=(sum((x-mx)*(y-my) for x,y in pairs)/variance) if variance>1e-18 else 0.0
    alpha=my-beta*mx
    actual=returns[split:]
    predicted=[alpha+beta*returns[i-1] for i in range(split,len(returns))]
    errors=[p-y for p,y in zip(predicted,actual)]
    baseline_errors=[-y for y in actual]
    mae=mean(abs(x) for x in errors)
    rmse=sqrt(mean(x*x for x in errors))
    baseline_mae=mean(abs(x) for x in baseline_errors)
    directional=sum((p>0)==(y>0) for p,y in zip(predicted,actual))/len(actual) if actual else None
    return {"status":"OOS_EVALUATED" if len(actual)>=30 else "INSUFFICIENT_OOS_SAMPLES",
            "model":"AR1_RESEARCH_BASELINE","model_version":"0.1.0",
            "training_samples":len(pairs),"oos_samples":len(actual),
            "alpha":alpha,"beta":beta,"oos_mae":mae,"oos_rmse":rmse,
            "zero_return_baseline_mae":baseline_mae,"directional_accuracy":directional,
            "beats_zero_return_mae":mae<baseline_mae,
            "probabilities_calibrated":False,"approval":"NOT_APPROVED_RESEARCH_ONLY"}

def run_engines(symbol: str, bars: dict[str,list[dict]], context: dict | None=None) -> list[dict]:
    context=context or {}
    outputs=[]
    m5=bars.get("M5",[]); m15=bars.get("M15",[]); h1=bars.get("H1",[]); h4=bars.get("H4",[]); d1=bars.get("D1",[])
    # 1. Scalp momentum: short-horizon EMA spread, M5/M15.
    v=[x["close"] for x in (m5 or m15)]
    e8,e21=_ema(v,8),_ema(v,21)
    outputs.append(_result("TECH_SCALP",symbol,"SCALP","AVAILABLE" if e8 is not None else "INSUFFICIENT_DATA",
        {"timeframe":"M5" if m5 else "M15","ema8":e8,"ema21":e21,"momentum":"UP" if e8 and e21 and e8>e21 else "DOWN" if e8 and e21 and e8<e21 else "UNKNOWN"}))
    # 2. Swing trend: M15/H1 agreement.
    a=[x["close"] for x in (m15 or h1)]
    f,s=_ema(a,9),_ema(a,21)
    outputs.append(_result("TECH_SWING",symbol,"SWING","AVAILABLE" if f is not None and s is not None else "INSUFFICIENT_DATA",
        {"timeframe":"M15" if m15 else "H1","ema9":f,"ema21":s,"trend":"UP" if f and s and f>s else "DOWN" if f and s and f<s else "UNKNOWN"}))
    # 3. Multi-day trend: H4/D1.
    a=[x["close"] for x in (h4 or d1)]
    f,s=_ema(a,21),_ema(a,55)
    outputs.append(_result("TECH_MULTI_DAY",symbol,"MULTI_DAY","AVAILABLE" if f is not None and s is not None else "INSUFFICIENT_DATA",
        {"timeframe":"H4" if h4 else "D1","ema21":f,"ema55":s,"trend":"UP" if f and s and f>s else "DOWN" if f and s and f<s else "UNKNOWN"}))
    # 4. Reversal observation: RSI extremes only flag review, not entries.
    a=[x["close"] for x in (m15 or m5)]
    r=_rsi(a)
    outputs.append(_result("TECH_REVERSAL",symbol,"SCALP","AVAILABLE" if r is not None else "INSUFFICIENT_DATA",
        {"rsi14":r,"observation":"OVERSOLD_WATCH" if r is not None and r<30 else "OVERBOUGHT_WATCH" if r is not None and r>70 else "NEUTRAL_OR_UNKNOWN"}))
    # 5. Statistical model research: AR(1) with strict chronological 70/30 holdout.
    a=[x["close"] for x in (h1 or m15)]
    ar1=_ar1_walk_forward(a)
    outputs.append(_result("FORECAST_STATISTICAL",symbol,"SWING",ar1["status"],ar1))
    # 6. AI forecast deliberately remains unavailable until a versioned, OOS-validated model is supplied.
    outputs.append(_result("FORECAST_AI",symbol,"MULTI_DAY","NOT_CONFIGURED",
        {"model_id":None,"reason":"No signed model artifact with verified out-of-sample evidence is configured."}))
    # 7. DXY is contextual only and never hard-vetoes pair research.
    dxy=context.get("dxy") if isinstance(context,dict) else None
    outputs.append(_result("CONTEXT_DXY",symbol,"ALL","AVAILABLE" if isinstance(dxy,dict) and dxy.get("valid") else "UNKNOWN",
        {"valid":bool(isinstance(dxy,dict) and dxy.get("valid")),
         "value":(dxy.get("value") or dxy.get("price") or dxy.get("close")) if isinstance(dxy,dict) else None,
         "source":dxy.get("source") if isinstance(dxy,dict) else None,
         "role":"context_only_no_hard_veto"}))
    # 8. Only high-impact news and macro releases enter this research context.
    news=context.get("news") if isinstance(context,dict) else None
    macro=context.get("economic_indicators") if isinstance(context,dict) else None
    news_events=(news.get("events") or []) if isinstance(news,dict) else []
    macro_events=(macro.get("events") or []) if isinstance(macro,dict) else []
    def compact(events):
        result=[]
        for event in events[:5] if isinstance(events,list) else []:
            if not isinstance(event,dict):
                continue
            result.append({
                "name":event.get("name") or event.get("eventName"),
                "currency":event.get("currency"),
                "impact":str(event.get("impact") or event.get("importance") or "").upper(),
                "event_at_ms":event.get("event_at_ms") or event.get("eventAtMs"),
                "actual":event.get("actual"),"forecast":event.get("forecast"),
                "previous":event.get("previous"),"unit":event.get("unit"),
            })
        return result
    news_known=isinstance(news,dict) and news.get("status") not in {"unknown","error",None}
    macro_known=isinstance(macro,dict) and macro.get("status") not in {"unknown","error",None}
    outputs.append(_result("CONTEXT_NEWS_MACRO",symbol,"ALL","AVAILABLE" if news_known or macro_known else "UNKNOWN",
        {"news_status":news.get("status") if isinstance(news,dict) else "unknown",
         "economic_indicators_status":macro.get("status") if isinstance(macro,dict) else "unknown",
         "high_impact_news_count":len(news_events) if isinstance(news_events,list) else 0,
         "high_impact_indicator_count":len(macro_events) if isinstance(macro_events,list) else 0,
         "high_impact_news":compact(news_events),
         "high_impact_indicators":compact(macro_events),
         "role":"context_only_no_hard_vote"}))
    return outputs
