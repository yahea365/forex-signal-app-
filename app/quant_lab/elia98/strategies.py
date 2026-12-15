"""Eight isolated strategy prototypes retained for offline research tests only.

They are not connected to the ELIA 98 status/decision API and are not approved
operational engines. They are not recovered METHOD-001..070 identities.
No order execution, external state writes, or ELIA QUANT signal-store coupling.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import math
from .macro_context import annotate_engine_outputs
import uuid

ENGINES = (
    ("ENGINE-01", "Trend & Market Structure", "trend_structure"),
    ("ENGINE-02", "Momentum & Oscillator", "momentum"),
    ("ENGINE-03", "Mean Reversion", "mean_reversion"),
    ("ENGINE-04", "Breakout & Retest", "breakout"),
    ("ENGINE-05", "Volatility & Range", "volatility"),
    ("ENGINE-06", "Multi-Timeframe Alignment", "multi_timeframe"),
    ("ENGINE-07", "Statistical Distribution", "statistics"),
    ("ENGINE-08", "Ensemble Forecast", "ensemble"),
)
HORIZON_FRAMES = {
    "SCALP": ("M5", "M15"),
    "SWING": ("H1", "H4"),
    "MULTI_DAY": ("H4", "D1"),
}
SYMBOLS = ("EURUSD", "GBPUSD")


def _ema(xs: list[float], n: int) -> float:
    a = 2.0 / (n + 1.0)
    out = xs[0]
    for x in xs[1:]:
        out = a*x + (1-a)*out
    return out


def _rsi(xs: list[float], n: int = 14) -> float:
    changes = [xs[i]-xs[i-1] for i in range(1, len(xs))]
    gains = sum(max(x, 0) for x in changes[-n:]) / n
    losses = sum(max(-x, 0) for x in changes[-n:]) / n
    if losses == 0:
        return 100.0 if gains else 50.0
    return 100.0 - 100.0/(1.0 + gains/losses)


def _atr(bars: list[dict[str, Any]], n: int = 14) -> float:
    tr=[]
    for i,b in enumerate(bars):
        prev=bars[i-1]["close"] if i else b["close"]
        tr.append(max(b["high"]-b["low"],abs(b["high"]-prev),abs(b["low"]-prev)))
    return sum(tr[-n:])/n


def _wait(engine_id: str, name: str, symbol: str, horizon: str, reason: str,
          snapshot_id: str | None, evaluated: bool = True) -> dict[str, Any]:
    return {
        "engine_id":engine_id,"engine_name":name,"engine_version":"1.0.0",
        "independent":True,"evaluated":evaluated,"implementation_status":"PROTOTYPE_SHADOW_ACTIVE",
        "identity_status":"NEW_OPERATIONAL_STRATEGY_NOT_HISTORICAL_METHOD",
        "method_mapping_status":"NOT_CLAIMED","method_ids":[],
        "symbol":symbol,"horizon":horizon,"side":"WAIT","status":"WAIT",
        "confidence":None,"entry":None,"stop_loss":None,"take_profits":[],
        "reason_code":"NO_VALID_SETUP","reason":reason,"warnings":[],
        "snapshot_id":snapshot_id,"valid_until_ms":None,"execution_enabled":False,
    }


def _signal(engine_id: str, name: str, symbol: str, horizon: str, side: str,
            confidence: float, entry: float, atr: float, snapshot_id: str | None,
            reason: str, spread_pips: float, valid_until_ms: int | None) -> dict[str, Any]:
    risk=max(atr*1.35, entry*0.00015)
    reward=[1.0,1.8,2.7]
    if side=="BUY":
        stop=entry-risk
        targets=[entry+risk*r for r in reward]
    else:
        stop=entry+risk
        targets=[entry-risk*r for r in reward]
    if stop<=0 or (side=="BUY" and not stop<entry<targets[0]<targets[1]<targets[2]) or (side=="SELL" and not targets[2]<targets[1]<targets[0]<entry<stop):
        return _wait(engine_id,name,symbol,horizon,"ساختار قیمت و حدضرر معتبر نیست.",snapshot_id)
    return {
        "engine_id":engine_id,"engine_name":name,"engine_version":"1.0.0",
        "independent":True,"evaluated":True,"implementation_status":"PROTOTYPE_SHADOW_ACTIVE",
        "identity_status":"NEW_OPERATIONAL_STRATEGY_NOT_HISTORICAL_METHOD",
        "method_mapping_status":"NOT_CLAIMED","method_ids":[],
        "symbol":symbol,"horizon":horizon,"side":side,"status":side,
        "confidence":round(max(0.50,min(0.82,confidence)),3),
        "confidence_type":"HEURISTIC_UNCALIBRATED_SCORE_NOT_PROBABILITY",
        "entry":round(entry,6),"stop_loss":round(stop,6),
        "take_profits":[round(x,6) for x in targets],
        "risk_distance":round(risk,6),"spread_pips":spread_pips,
        "reason_code":"STRATEGY_CONDITIONS_MET","reason":reason,
        "warnings":["RESEARCH_SHADOW_ONLY","NOT_SCIENTIFICALLY_APPROVED","NOT_HISTORICAL_METHOD_MAPPING","UNCALIBRATED_HEURISTIC_SCORE_NOT_PROBABILITY","NO_DECISION_AGGREGATION","NO_BROKER_EXECUTION"],
        "snapshot_id":snapshot_id,"valid_until_ms":valid_until_ms,"execution_enabled":False,
    }


def _evaluate(engine_index: int, symbol: str, horizon: str, bars: list[dict[str,Any]],
              quote: dict[str,Any], snapshot_id: str | None,
              higher: list[dict[str,Any]] | None = None) -> dict[str,Any]:
    engine_id,name,key=ENGINES[engine_index]
    if len(bars)<60:
        return _wait(engine_id,name,symbol,horizon,"حداقل ۶۰ کندل بسته و معتبر لازم است.",snapshot_id)
    closes=[float(b["close"]) for b in bars]
    if not all(math.isfinite(x) and x>0 for x in closes):
        return _wait(engine_id,name,symbol,horizon,"دادهٔ قیمت نامعتبر است.",snapshot_id)
    atr=_atr(bars)
    if not math.isfinite(atr) or atr<=0:
        return _wait(engine_id,name,symbol,horizon,"ATR قابل محاسبه نیست.",snapshot_id)
    bid=float(quote["bid"]); ask=float(quote["ask"])
    spread=float(quote.get("spread_pips",999))
    if bid<=0 or ask<bid or spread>(0.8 if symbol=="EURUSD" else 1.2):
        return _wait(engine_id,name,symbol,horizon,"قیمت Bid/Ask یا اسپرد معتبر نیست.",snapshot_id)
    fast=_ema(closes[-80:],12); slow=_ema(closes[-80:],26)
    rsi=_rsi(closes)
    last=closes[-1]
    side=None; confidence=.55; why=""
    if key=="trend_structure":
        if fast>slow and closes[-1]>closes[-5] and closes[-1]>closes[-10]:
            side="BUY"; confidence=.58; why="هم‌جهتی EMA12/EMA26 و ساختار صعودی بسته‌شده."
        elif fast<slow and closes[-1]<closes[-5] and closes[-1]<closes[-10]:
            side="SELL"; confidence=.58; why="هم‌جهتی EMA12/EMA26 و ساختار نزولی بسته‌شده."
    elif key=="momentum":
        if rsi>=55 and fast>slow: side="BUY"; confidence=.57; why=f"مومنتوم صعودی؛ RSI={rsi:.1f}."
        elif rsi<=45 and fast<slow: side="SELL"; confidence=.57; why=f"مومنتوم نزولی؛ RSI={rsi:.1f}."
    elif key=="mean_reversion":
        mean=sum(closes[-20:])/20
        z=(last-mean)/atr
        if z<=-1.6 and rsi<38: side="BUY"; confidence=.56; why=f"انحراف منفی از میانگین و فشار فروش؛ z={z:.2f}."
        elif z>=1.6 and rsi>62: side="SELL"; confidence=.56; why=f"انحراف مثبت از میانگین و فشار خرید؛ z={z:.2f}."
    elif key=="breakout":
        hi=max(b["high"] for b in bars[-21:-1]); lo=min(b["low"] for b in bars[-21:-1])
        if last>hi and closes[-2]<=hi: side="BUY"; confidence=.60; why="شکست سقف ۲۰ کندل با تأیید بسته‌شدن."
        elif last<lo and closes[-2]>=lo: side="SELL"; confidence=.60; why="شکست کف ۲۰ کندل با تأیید بسته‌شدن."
    elif key=="volatility":
        recent=[b["high"]-b["low"] for b in bars[-10:]]
        base=[b["high"]-b["low"] for b in bars[-40:-10]]
        ratio=(sum(recent)/10)/(sum(base)/30) if sum(base)>0 else 0
        if ratio>1.35 and last>fast: side="BUY"; confidence=.55; why=f"گسترش دامنه همراه با جهت مثبت؛ نسبت دامنه={ratio:.2f}."
        elif ratio>1.35 and last<fast: side="SELL"; confidence=.55; why=f"گسترش دامنه همراه با جهت منفی؛ نسبت دامنه={ratio:.2f}."
    elif key=="multi_timeframe":
        if higher and len(higher)>=30:
            hc=[float(b["close"]) for b in higher]
            hf=_ema(hc[-60:],12); hs=_ema(hc[-60:],26)
            if fast>slow and hf>hs: side="BUY"; confidence=.62; why="هم‌جهتی تایم‌فریم اجرایی و تایم‌فریم بالاتر."
            elif fast<slow and hf<hs: side="SELL"; confidence=.62; why="هم‌جهتی نزولی تایم‌فریم اجرایی و تایم‌فریم بالاتر."
        else:
            return _wait(engine_id,name,symbol,horizon,"تاریخچهٔ تایم‌فریم بالاتر کافی نیست.",snapshot_id)
    elif key=="statistics":
        returns=[(closes[i]/closes[i-1])-1 for i in range(1,len(closes))]
        mu=sum(returns[-40:])/40
        var=sum((x-mu)**2 for x in returns[-40:])/39
        sd=math.sqrt(var) if var>0 else 0
        score=mu/sd if sd else 0
        if score>.22: side="BUY"; confidence=.55+min(.08,score*.05); why=f"میانگین بازده نرمال‌شده مثبت؛ score={score:.2f}."
        elif score<-.22: side="SELL"; confidence=.55+min(.08,abs(score)*.05); why=f"میانگین بازده نرمال‌شده منفی؛ score={score:.2f}."
    elif key=="ensemble":
        votes=[]
        if fast>slow: votes.append(1)
        elif fast<slow: votes.append(-1)
        if rsi>55: votes.append(1)
        elif rsi<45: votes.append(-1)
        mean=sum(closes[-20:])/20
        if last>mean: votes.append(1)
        elif last<mean: votes.append(-1)
        total=sum(votes)
        if total>=2: side="BUY"; confidence=.58; why="رأی اکثریت سه مؤلفهٔ روند، RSI و فاصله از میانگین."
        elif total<=-2: side="SELL"; confidence=.58; why="رأی اکثریت نزولی سه مؤلفهٔ روند، RSI و فاصله از میانگین."
    if not side:
        return _wait(engine_id,name,symbol,horizon,"شرایط اختصاصی این موتور برای BUY/SELL کامل نیست؛ موتور اجرا شد و WAIT داد.",snapshot_id)
    entry=ask if side=="BUY" else bid
    frame_ms = {"SCALP": 300_000, "SWING": 3_600_000, "MULTI_DAY": 14_400_000}[horizon]
    last_bar_ts = int(bars[-1].get("ts") or 0)
    valid_until_ms = last_bar_ts + (2 * frame_ms) if last_bar_ts > 0 else None
    return _signal(engine_id,name,symbol,horizon,side,confidence,entry,atr,
                   snapshot_id,why,spread,valid_until_ms)


def run_all_engines(snapshot: dict[str,Any]) -> list[dict[str,Any]]:
    """Evaluate every independent engine for both pairs and all three horizons."""
    outputs=[]
    if not isinstance(snapshot,dict) or snapshot.get("data_valid") is not True:
        for symbol in SYMBOLS:
            for horizon in HORIZON_FRAMES:
                for engine_id,name,_ in ENGINES:
                    outputs.append(_wait(engine_id,name,symbol,horizon,"اسنپ‌شات بازار معتبر نیست؛ امکان محاسبهٔ معتبر وجود ندارد.",None,evaluated=False))
        return annotate_engine_outputs(outputs, snapshot)
    bars_map=snapshot.get("bars") or {}; quotes=snapshot.get("quotes") or {}
    for symbol in SYMBOLS:
        quote=quotes.get(symbol) or {}
        for horizon,(frame,higher_frame) in HORIZON_FRAMES.items():
            series=((bars_map.get(symbol) or {}).get(frame) or [])
            higher=((bars_map.get(symbol) or {}).get(higher_frame) or [])
            for idx in range(8):
                outputs.append(_evaluate(idx,symbol,horizon,series,quote,
                                         snapshot.get("snapshot_id"),higher))
    return annotate_engine_outputs(outputs, snapshot)
