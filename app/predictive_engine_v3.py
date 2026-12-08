"""ELIA Predictive Engine V3 - research-only, deterministic OHLC intelligence.

Separates move readiness, directional forecast, regime, entry trigger and risk
geometry. Scores are heuristic ranks, NOT calibrated probabilities. Closed bars
only; no broker execution or production integration. The comparison adapter
validates timestamps and completeness before calling this module.
"""
from __future__ import annotations
from math import isfinite
from statistics import median
from typing import Any, Mapping, Sequence


def _rows(bars: Sequence[Any]):
    rows=[]
    for b in bars or ():
        try: o,h,l,c=map(float,(b.open,b.high,b.low,b.close))
        except (AttributeError,TypeError,ValueError): return None
        if not all(isfinite(x) and x>0 for x in (o,h,l,c)) or h<max(o,c,l) or l>min(o,c,h): return None
        rows.append((o,h,l,c))
    return rows


def _ema(values, period):
    if not values: return 0.0
    alpha=2.0/(period+1.0); out=values[0]
    for x in values[1:]: out=alpha*x+(1-alpha)*out
    return out


def _atr(rows, period=14):
    if len(rows)<period+1: return 0.0
    tr=[]
    for i in range(1,len(rows)):
        _,h,l,_=rows[i]; pc=rows[i-1][3]
        tr.append(max(h-l,abs(h-pc),abs(l-pc)))
    return sum(tr[-period:])/period


def _rsi(closes, period=14):
    if len(closes)<period+1: return 50.0
    changes=[closes[i]-closes[i-1] for i in range(1,len(closes))]
    gains=sum(max(x,0) for x in changes[-period:])/period
    losses=sum(max(-x,0) for x in changes[-period:])/period
    if losses==0: return 100.0 if gains else 50.0
    return 100.0-100.0/(1.0+gains/losses)


def _clamp(x,lo=0.0,hi=1.0): return max(lo,min(hi,x))


def _frame(bars, spread=None):
    rows=_rows(bars)
    if rows is None or len(rows)<65:
        return {"valid":False,"reason":"NEED_65_VALID_CLOSED_BARS"}
    closes=[r[3] for r in rows]; highs=[r[1] for r in rows]; lows=[r[2] for r in rows]
    atr=_atr(rows)
    if atr<=0: return {"valid":False,"reason":"ATR_UNAVAILABLE"}
    e20,e50,e200=_ema(closes,20),_ema(closes,50),_ema(closes, min(200,len(closes)))
    # normalized drift on recent 12/24/48-bar windows
    drift={}
    for n in (12,24,48):
        drift[n]=(closes[-1]-closes[-n-1])/atr
    path=sum(abs(closes[i]-closes[i-1]) for i in range(len(closes)-24,len(closes)))
    efficiency=abs(closes[-1]-closes[-25])/path if path else 0.0
    slope=(closes[-1]-closes[-9])/atr
    rsi=_rsi(closes)
    dist20=(closes[-1]-e20)/atr
    recent_range=max(highs[-20:-1])-min(lows[-20:-1])
    compression=(max(highs[-8:])-min(lows[-8:]))/(recent_range or atr)
    last=rows[-1]; rng=max(last[1]-last[2],1e-12)
    close_loc=(last[3]-last[2])/rng
    upper_wick=(last[1]-max(last[0],last[3]))/rng
    lower_wick=(min(last[0],last[3])-last[2])/rng
    prior_high=max(highs[-21:-1]); prior_low=min(lows[-21:-1])
    breakout_up=last[3]>prior_high; breakout_down=last[3]<prior_low
    # ATR expansion relative to its trailing baseline
    trs=[max(rows[i][1]-rows[i][2],abs(rows[i][1]-rows[i-1][3]),abs(rows[i][2]-rows[i-1][3])) for i in range(1,len(rows))]
    atr_hist=[sum(trs[i-14:i])/14 for i in range(14,len(trs)+1)]
    base=median(atr_hist[-50:-1]) if len(atr_hist)>2 else atr
    atr_ratio=atr/base if base else 1.0
    spread_ratio=None
    if spread is not None:
        try: sp=float(spread)
        except (TypeError,ValueError): sp=float("nan")
        if not isfinite(sp) or sp<0: return {"valid":False,"reason":"INVALID_SPREAD"}
        spread_ratio=sp/atr
    return {"valid":True,"rows":rows,"close":closes[-1],"atr":atr,"ema20":e20,"ema50":e50,"ema200":e200,
            "rsi":rsi,"dist_ema20_atr":dist20,"drift":drift,"slope_atr":slope,
            "efficiency":efficiency,"compression_ratio":compression,"atr_ratio":atr_ratio,
            "close_location":close_loc,"upper_wick":upper_wick,"lower_wick":lower_wick,
            "breakout_up":breakout_up,"breakout_down":breakout_down,
            "prior_high":prior_high,"prior_low":prior_low,"spread_to_atr":spread_ratio}


def predict_horizon(bars: Sequence[Any], horizon: str, spread: float|None=None) -> dict:
    """Directional and move-activity forecast plus non-binding entry/risk plan."""
    f=_frame(bars,spread)
    if not f["valid"]:
        return {"horizon":horizon,"status":"WAIT","bias":"WAIT","reason":f["reason"],"is_entry_signal":False}
    c,atr=f["close"],f["atr"]
    up=0.0; down=0.0; reasons=[]
    # Multi-scale momentum and EMA structure contribute gradually, never as single hard gates.
    for n,w in ((12,.20),(24,.28),(48,.22)):
        v=f["drift"][n]
        up+=w*_clamp((v+0.15)/1.8); down+=w*_clamp((-v+0.15)/1.8)
    up+=.12*float(f["ema20"]>f["ema50"])+.08*float(f["ema50"]>f["ema200"])
    down+=.12*float(f["ema20"]<f["ema50"])+.08*float(f["ema50"]<f["ema200"])
    up+=.10*_clamp((f["close_location"]-.35)/.65)
    down+=.10*_clamp((.65-f["close_location"])/.65)
    up+=.10*_clamp((f["lower_wick"]-.15)/.55)
    down+=.10*_clamp((f["upper_wick"]-.15)/.55)
    up+=.08*float(f["breakout_up"]); down+=.08*float(f["breakout_down"])
    # Trend quality moderates confidence without suppressing early transition setups.
    directional=max(up,down); edge=up-down
    bias="BUY" if edge>.055 else "SELL" if edge<-.055 else "NEUTRAL"
    move_score=_clamp(.42 + .24*min(f["atr_ratio"],2.0)/2.0 + .20*(1.0-f["compression_ratio"]) + .14*min(abs(f["slope_atr"])/1.5,1.0))
    if f["compression_ratio"]<.55: reasons.append("RANGE_COMPRESSION")
    if f["atr_ratio"]>1.35: reasons.append("VOLATILITY_EXPANSION")
    if f["efficiency"]>.42: reasons.append("DIRECTIONAL_EFFICIENCY")
    if f["breakout_up"] or f["breakout_down"]: reasons.append("CLOSED_RANGE_BREAK")
    if abs(edge)<.055: reasons.append("DIRECTIONAL_EDGE_UNCLEAR")
    score=_clamp(.5+abs(edge)*.85)
    # Entry triggers: breakout, pullback reclaim near EMA20, or confirmed rejection wick.
    direction=1 if bias=="BUY" else -1 if bias=="SELL" else 0
    pullback=(abs(f["dist_ema20_atr"])<=1.05 and
              ((direction>0 and c>=f["ema20"] and f["close_location"]>.55) or
               (direction<0 and c<=f["ema20"] and f["close_location"]<.45)))
    rejection=(direction>0 and f["lower_wick"]>.38 and f["close_location"]>.62) or (direction<0 and f["upper_wick"]>.38 and f["close_location"]<.38)
    breakout=(direction>0 and f["breakout_up"]) or (direction<0 and f["breakout_down"])
    late=False
    if horizon=="SWING":
        # Explicitly avoid selling after an extended downside impulse or buying after an exhausted rally.
        late=(direction<0 and (f["rsi"]<27 or f["dist_ema20_atr"]<-2.0)) or (direction>0 and (f["rsi"]>78 or f["dist_ema20_atr"]>2.0))
        if late: reasons.append("LATE_TREND_EXHAUSTION_WAIT_FOR_PULLBACK")
    # Scalp countertrend is allowed when local reversal evidence outweighs the large-timeframe bias;
    # this function sees only its own timeframe, so no H4/D1 veto is applied.
    setup=breakout or pullback or rejection
    cost_ok=f["spread_to_atr"] is None or f["spread_to_atr"]<=.16
    if not cost_ok: reasons.append("SPREAD_COST_WARNING")
    entry_status="ENTRY_READY" if direction and setup and not late and cost_ok and score>=.54 else "EARLY" if direction and (setup or move_score>=.68) else "WAIT"
    entry=c
    if direction>0:
        stop=min(min(x[2] for x in f["rows"][-8:])-0.18*atr, entry-1.15*atr)
        target=entry+max(1.55*atr, (entry-stop)*1.45)
    elif direction<0:
        stop=max(max(x[1] for x in f["rows"][-8:])+0.18*atr, entry+1.15*atr)
        target=entry-max(1.55*atr, (stop-entry)*1.45)
    else: stop=target=None
    zone={"low":round(c-.18*atr,8),"high":round(c+.18*atr,8)} if direction else None
    if direction and not setup: reasons.append("WAITING_FOR_PULLBACK_OR_TRIGGER")
    return {"source_label":"Elia","source_color":"#168BFF","source_badge":"ELIA","horizon":horizon,"status":entry_status,"bias":bias,"directional_score":round(score,3),
            "move_readiness_score":round(move_score,3),"edge":round(edge,3),
            "regime":"TREND" if f["efficiency"]>.38 else "TRANSITION" if f["efficiency"]>.18 else "RANGE",
            "entry_zone":zone,"entry_reference":round(entry,8) if direction else None,
            "stop_loss":round(stop,8) if stop is not None else None,
            "take_profit":round(target,8) if target is not None else None,
            "risk_reward":round(abs(target-entry)/abs(entry-stop),2) if stop is not None and entry!=stop else None,
            "rsi":round(f["rsi"],1),"distance_ema20_atr":round(f["dist_ema20_atr"],2),
            "atr":round(atr,8),"spread_to_atr":round(f["spread_to_atr"],4) if f["spread_to_atr"] is not None else None,
            "trigger":{"breakout":breakout,"pullback_reclaim":pullback,"rejection":rejection},
            "reasons":reasons,"is_entry_signal":entry_status=="ENTRY_READY",
            "probability_claim":False,"closed_bars_only":True}


def elia_predictive_engine_v3(timeframes: Mapping[str,Sequence[Any]], spreads: Mapping[str,float]|None=None) -> dict:
    """Produce independent scalp, swing and multi-day forecasts; research only."""
    spreads=spreads or {}
    scalp_bars=timeframes.get("M5") or timeframes.get("M15")
    scalp_tf="M5" if timeframes.get("M5") else "M15"
    scalp=predict_horizon(scalp_bars,"SCALP_5_60M",spreads.get(scalp_tf)) if scalp_bars else predict_horizon([],"SCALP_5_60M")
    swing=predict_horizon(timeframes.get("H1"),"SWING",spreads.get("H1")) if timeframes.get("H1") else predict_horizon([],"SWING")
    h4=predict_horizon(timeframes.get("H4"),"CONTEXT_H4") if timeframes.get("H4") else predict_horizon([],"CONTEXT_H4")
    d1=predict_horizon(timeframes.get("D1"),"CONTEXT_D1") if timeframes.get("D1") else predict_horizon([],"CONTEXT_D1")
    if swing["bias"] in ("BUY","SELL"):
        opp=[x for x in (h4,d1) if x["bias"] in ("BUY","SELL") and x["bias"]!=swing["bias"]]
        swing["higher_timeframe_opposition"]=len(opp)
        if opp and swing["status"]=="ENTRY_READY":
            swing["status"]="EARLY"; swing["is_entry_signal"]=False
            swing["reasons"].append("HIGHER_TIMEFRAME_CONFLICT_REQUIRES_SMALLER_OR_LATER_ENTRY")
    context_ready = h4.get("status") != "WAIT" and d1.get("status") != "WAIT"
    multi_bias = ("BUY" if h4["bias"] == "BUY" and d1["bias"] == "BUY"
                  else "SELL" if h4["bias"] == "SELL" and d1["bias"] == "SELL"
                  else "NEUTRAL") if context_ready else "WAIT"
    multi_status = ("FORECAST_UP" if multi_bias == "BUY"
                    else "FORECAST_DOWN" if multi_bias == "SELL"
                    else "SCENARIOS_MIXED") if context_ready else "WAIT"
    multi_score = round((h4.get("directional_score", 0.0) + d1.get("directional_score", 0.0)) / 2, 3) if context_ready else 0.0
    multi={"horizon":"MULTIDAY_2_5D","bias":multi_bias,
           "status":multi_status,"score":multi_score,
           "is_entry_signal":False,"probability_claim":False,
           "H4":h4,"D1":d1}
    # Compact blue source marker, shared by all three forecast horizons.
    for item in (scalp, swing, multi):
        item["source_label"] = "Elia"
        item["source_color"] = "#168BFF"
        item["source_badge"] = "ELIA"
    return {"engine":"ELIA_PREDICTIVE_V3","scalp":scalp,"swing":swing,"multi_day":multi,
            "safety":{"research_only":True,"live_engine_connected":False,"trade_execution":False,
                      "scores_are_calibrated_probabilities":False}}
