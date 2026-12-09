"""ELIA sequential regime-shift monitor V1 (research-only).

A two-sided standardized CUSUM detects persistent mean-return shifts. An
EWMA/range-volatility ratio independently flags volatility regime changes.
The module reports evidence and an event timestamp/index, never a BUY/SELL
instruction. Thresholds are heuristics requiring walk-forward calibration.
"""
from __future__ import annotations
from math import isfinite, log, sqrt
from statistics import median
from typing import Any, Sequence


def _closes(bars: Sequence[Any]) -> list[float] | None:
    out=[]
    for b in bars:
        try:
            o,h,lo,c=map(float,(b.open,b.high,b.low,b.close))
        except (AttributeError,TypeError,ValueError):
            return None
        if not all(isfinite(x) and x>0 for x in (o,h,lo,c)):
            return None
        if h<max(o,c,lo) or lo>min(o,h,c):
            return None
        out.append(c)
    return out


def _median_abs(values):
    return median([abs(x) for x in values]) if values else 0.0


def regime_shift_monitor(bars: Sequence[Any], *, baseline_window: int=80,
                         cusum_drift: float=0.25, cusum_threshold: float=5.0,
                         ewma_lambda: float=0.10) -> dict:
    if baseline_window<30 or cusum_drift<=0 or cusum_threshold<=0 or not 0<ewma_lambda<=1:
        raise ValueError("Invalid regime monitor parameters")
    closes=_closes(bars)
    if closes is None or len(closes)<baseline_window+20:
        return {"state":"UNKNOWN","reason":"INSUFFICIENT_OR_INVALID_CLOSED_BARS",
                "directional_event":False,"volatility_event":False}
    rets=[log(b/a) for a,b in zip(closes,closes[1:])]
    # Baseline is fixed before the monitored tail; no rolling leakage into reference.
    split=len(rets)-20
    base=rets[max(0,split-baseline_window):split]
    tail=rets[split:]
    if len(base)<baseline_window:
        return {"state":"UNKNOWN","reason":"BASELINE_UNAVAILABLE",
                "directional_event":False,"volatility_event":False}
    mu=sum(base)/len(base)
    var=sum((x-mu)**2 for x in base)/(len(base)-1)
    sigma=sqrt(var) if var>0 else 0.0
    if sigma<=0 or not isfinite(sigma):
        return {"state":"UNKNOWN","reason":"BASELINE_VARIANCE_ZERO",
                "directional_event":False,"volatility_event":False}
    # CUSUM accumulators reset after a threshold crossing; only closed returns.
    pos=neg=0.0
    events=[]
    for i,r in enumerate(tail):
        z=(r-mu)/sigma
        pos=max(0.0,pos+z-cusum_drift)
        neg=min(0.0,neg+z+cusum_drift)
        if pos>=cusum_threshold:
            events.append({"offset":i,"direction":"POSITIVE_SHIFT","cusum":round(pos,3)})
            pos=0.0; neg=0.0
        elif neg<=-cusum_threshold:
            events.append({"offset":i,"direction":"NEGATIVE_SHIFT","cusum":round(neg,3)})
            pos=0.0; neg=0.0
    # EWMA variance compared with the historical baseline variance.
    ewma=var
    for r in tail:
        ewma=(1-ewma_lambda)*ewma+ewma_lambda*(r-mu)**2
    vol_ratio=ewma/var
    vol_state="VOLATILITY_EXPANSION" if vol_ratio>=2.0 else (
        "VOLATILITY_CONTRACTION" if vol_ratio<=0.5 else "VOLATILITY_NORMAL")
    direction=events[-1]["direction"] if events else "NO_CONFIRMED_SHIFT"
    return {
        "state":"SHIFT_DETECTED" if events else "NO_CONFIRMED_SHIFT",
        "directional_event":bool(events),
        "latest_event":events[-1] if events else None,
        "event_count":len(events),
        "directional_read":direction,
        "volatility_state":vol_state,
        "ewma_to_baseline_variance":round(vol_ratio,3),
        "baseline_mean_return":mu,
        "baseline_return_sigma":sigma,
        "monitored_closed_returns":len(tail),
        "probability_claim":False,
        "trade_signal":False,
        "note":"Sequential regime evidence only; not a calibrated probability or entry signal."
    }
