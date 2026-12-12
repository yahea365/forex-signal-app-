"""ELIA scenario forecast V1 (research only).

Creates explicit bullish, bearish and neutral scenarios from closed OHLC bars.
It does not issue entries, stops, targets, or calibrated probabilities.
"""
from __future__ import annotations
from math import isfinite
from statistics import median
from typing import Any, Sequence

def _rows(bars: Sequence[Any]):
    rows=[]
    for b in bars:
        try:
            o,h,l,c=map(float,(b.open,b.high,b.low,b.close))
        except (AttributeError,TypeError,ValueError):
            return None
        if not all(isfinite(x) and x>0 for x in (o,h,l,c)) or h<max(o,c,l) or l>min(o,c,h):
            return None
        rows.append((o,h,l,c))
    return rows

def scenario_forecast(bars: Sequence[Any], *, direction: str="NEUTRAL",
                      lookback: int=20, atr_period: int=14,
                      breakout_buffer_atr: float=0.10) -> dict:
    """Return conditional scenarios, not a directional trade recommendation."""
    if lookback < 5 or atr_period < 2 or breakout_buffer_atr < 0:
        raise ValueError("Invalid scenario parameters")
    rows=_rows(bars)
    if rows is None or len(rows)<max(lookback+1,atr_period+2):
        return {"state":"UNKNOWN","reason":"INSUFFICIENT_OR_INVALID_CLOSED_BARS",
                "probability_claim":False,"is_entry_signal":False}
    trs=[]
    for i in range(1,len(rows)):
        _,h,l,_=rows[i]; prev=rows[i-1][3]
        trs.append(max(h-l,abs(h-prev),abs(l-prev)))
    atrs=[sum(trs[i-atr_period:i])/atr_period for i in range(atr_period,len(trs)+1)]
    atr=atrs[-1]
    baseline=median(atrs[-min(40,len(atrs)):])
    if not isfinite(atr) or atr<=0 or not isfinite(baseline) or baseline<=0:
        return {"state":"UNKNOWN","reason":"ATR_UNAVAILABLE","probability_claim":False,
                "is_entry_signal":False}
    ref=rows[-lookback-1:-1]
    recent_high=max(x[1] for x in ref)
    recent_low=min(x[2] for x in ref)
    close=rows[-1][3]
    buffer=atr*breakout_buffer_atr
    bull={"condition":"CLOSED_CLOSE_ABOVE_TRIGGER",
          "trigger_above":round(recent_high+buffer,8),
          "invalidation_below":round(recent_low-buffer,8)}
    bear={"condition":"CLOSED_CLOSE_BELOW_TRIGGER",
          "trigger_below":round(recent_low-buffer,8),
          "invalidation_above":round(recent_high+buffer,8)}
    neutral={"condition":"PRICE_REMAINS_INSIDE_REFERENCE_RANGE",
             "range_low":round(recent_low,8),"range_high":round(recent_high,8),
             "invalidated_by":"CLOSED_BREAKOUT_OUTSIDE_RANGE"}
    direction=direction.upper()
    if direction not in ("BUY","SELL","NEUTRAL","WAIT"):
        direction="NEUTRAL"
    if direction=="BUY":
        lead="BULLISH"
    elif direction=="SELL":
        lead="BEARISH"
    else:
        lead="NEUTRAL"
    return {"state":"SCENARIOS_READY","reference_close":round(close,8),
            "atr":round(atr,8),"atr_vs_recent_median":round(atr/baseline,3),
            "leading_scenario":lead,"bullish":bull,"bearish":bear,"neutral":neutral,
            "note":"Conditional price scenarios only; no probability, entry, stop or target.",
            "probability_claim":False,"is_entry_signal":False}
