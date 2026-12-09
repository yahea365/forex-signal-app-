"""Research-only ensemble and macro-context diagnostics for ELIA QUANT."""
from __future__ import annotations
from math import isfinite
from typing import Any

def _prob(payload: dict[str, Any], horizon: str) -> dict[str, float] | None:
    h=(payload.get("horizons") or {}).get(horizon)
    if not isinstance(h,dict) or not h:
        return None
    if not any(k in h for k in ("probability_down_pct","probability_flat_pct",
                                "probability_up_pct","model_probability_up_pct",
                                "probabilities")):
        return None
    # Statistical engine exposes probability_up/down fields; predictive AI exposes
    # DOWN/FLAT/UP percentages. Normalize without claiming calibration.
    if all(k in h for k in ("probability_down_pct","probability_flat_pct","probability_up_pct")):
        vals=[float(h[k])/100 for k in ("probability_down_pct","probability_flat_pct","probability_up_pct")]
    elif isinstance(h.get("probabilities"),dict):
        p=h["probabilities"]
        vals=[float(p.get(k,0)) for k in ("DOWN","FLAT","UP")]
    else:
        up=float(h.get("probability_up_pct",h.get("model_probability_up_pct",0)) or 0)/100
        down=float(h.get("probability_down_pct",h.get("model_probability_down_pct",0)) or 0)/100
        vals=[down,max(0.0,1-up-down),up]
    if not all(isfinite(x) and 0<=x<=1 for x in vals) or sum(vals)<=0:
        return None
    total=sum(vals)
    return {"DOWN":vals[0]/total,"FLAT":vals[1]/total,"UP":vals[2]/total}

def build_ensemble(statistical: dict[str,Any], ai: dict[str,Any], horizon: str="24h") -> dict[str,Any]:
    a=_prob(statistical,horizon); b=_prob(ai,horizon)
    if a is None or b is None:
        return {"state":"INSUFFICIENT_MODELS","horizon":horizon,"models_used":int(a is not None)+int(b is not None),
                "calibration":"NOT_CALIBRATED","trade_vote":False}
    # Equal-weight transparent research blend. No performance weights until
    # out-of-sample ledger has enough resolved forecasts.
    blend={k:(a[k]+b[k])/2 for k in ("DOWN","FLAT","UP")}
    side=max(blend,key=blend.get)
    margin=blend[side]-sorted(blend.values())[-2]
    agreement=max(a,key=a.get)==max(b,key=b.get)
    return {"state":"AGREE" if agreement else "DISAGREE","horizon":horizon,
            "model_probabilities":{"statistical":a,"predictive_ai":b},
            "blended_distribution":blend,"leading_class":side,
            "agreement":agreement,"margin":round(margin,4),
            "calibration":"UNCALIBRATED","weights":"equal_research_only",
            "trade_vote":False}

def validate_rate_differentials(context: Any, pair: str, now_ms: int,
                                max_age_ms: int=7*24*60*60*1000) -> dict[str,Any]:
    """Validate supplied 2Y yields; does not fetch or infer live bond data."""
    if pair not in ("EURUSD","GBPUSD") or not isinstance(context,dict):
        return {"state":"UNAVAILABLE","reason":"ساختار نرخ بهره موجود نیست"}
    base="DE" if pair=="EURUSD" else "GB"
    required=("US",base)
    values={}
    for country in required:
        item=context.get(country)
        if not isinstance(item,dict): return {"state":"UNAVAILABLE","reason":f"بازده دوساله {country} موجود نیست"}
        try:
            value=float(item["yield_pct"]); ts=int(item["ts"]); source=str(item["source"]).strip()
        except (KeyError,TypeError,ValueError,OverflowError):
            return {"state":"UNAVAILABLE","reason":f"داده بازده دوساله {country} ناقص است"}
        if not isfinite(value) or not source or ts>now_ms or now_ms-ts>max_age_ms:
            return {"state":"STALE_OR_INVALID","reason":f"داده بازده دوساله {country} قدیمی یا نامعتبر است"}
        values[country]={"yield_pct":value,"ts":ts,"source":source}
    return {"state":"READY","pair":pair,"spread_percentage_points":round(values["US"]["yield_pct"]-values[base]["yield_pct"],4),
            "components":values,"meaning":"US minus Germany" if pair=="EURUSD" else "US minus UK",
            "role":"macro_feature_candidate_only_not_a_trade_vote"}
