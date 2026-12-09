"""Heuristic price-zone recurrence diagnostics; not a validated dynamical attractor."""
from __future__ import annotations
from math import isfinite
from typing import Any

def detect_price_attractors(rows: Any, lookback: int=240, min_touches: int=3) -> dict[str,Any]:
    if not isinstance(rows,list):
        return {"state":"UNAVAILABLE","zones":[],"warning":"قیمت جذب‌کننده قطعی نیست؛ تشخیص صرفاً اکتشافی است."}
    pts=[]
    for r in rows[-lookback:]:
        if not isinstance(r,dict): continue
        try:
            hi=float(r["high"]); lo=float(r["low"]); cl=float(r["close"])
            if all(isfinite(x) and x>0 for x in (hi,lo,cl)) and hi>=cl>=lo: pts.extend((hi,lo))
        except (KeyError,TypeError,ValueError): continue
    if len(pts)<30:
        return {"state":"WAIT","zones":[],"warning":"داده کافی برای تشخیص ناحیه تکرارشونده نیست."}
    # Cluster nearby swing extrema using a tolerance derived from the observed
    # median candle range; only recurring zones are reported.
    ranges=[]
    for r in rows[-lookback:]:
        try: ranges.append(float(r["high"])-float(r["low"]))
        except (KeyError,TypeError,ValueError): pass
    ranges.sort()
    tol=max((ranges[len(ranges)//2] if ranges else 0)*0.35,1e-8)
    pts.sort(); clusters=[]
    for p in pts:
        if not clusters or p-sum(clusters[-1])/len(clusters[-1])>tol: clusters.append([p])
        else: clusters[-1].append(p)
    zones=[]
    for c in clusters:
        if len(c)>=min_touches:
            zones.append({"level":round(sum(c)/len(c),6),"touches":len(c),
                          "distance_from_last_close_pct":None})
    last=float(rows[-1]["close"])
    for z in zones: z["distance_from_last_close_pct"]=round((z["level"]/last-1)*100,4)
    zones.sort(key=lambda z:(abs(z["distance_from_last_close_pct"]),-z["touches"]))
    return {"state":"AVAILABLE" if zones else "NO_REPEATED_ZONES","zones":zones[:12],
            "tolerance_price":round(tol,8),"method":"clustered repeated OHLC highs/lows",
            "warning":"ناحیه تکرارشونده اکتشافی است؛ اثبات attractor یا حمایت/مقاومت معتبر نیست."}
