"""USDJPY-specific six-motor research overlay for ELIA QUANT.

Uses only supplied, validated closed candles and quotes. Missing macro/rate inputs
remain unavailable; no synthetic data, broker execution, or order routing.
"""
from __future__ import annotations
from math import isfinite
from statistics import mean
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any, Sequence

MODEL_VERSION = "elia-quant-usdjpy-v1.0"
SYMBOL = "USDJPY"
PIP_SIZE = 0.01
PRICE_DECIMALS = 3
MOTOR_IDS = (
    "USDJPY-TREND", "USDJPY-BREAKOUT", "USDJPY-MEAN-REVERSION",
    "USDJPY-MOMENTUM", "USDJPY-SESSION-BREAKOUT", "USDJPY-CARRY",
)


def _v(value: Any) -> float | None:
    try:
        x = float(value)
        return x if isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _bars(rows: Sequence[Any]) -> list[dict[str, float]]:
    out = []
    for row in rows or []:
        def get(name: str) -> float:
            return float(getattr(row, name) if not isinstance(row, dict) else row[name])
        try:
            o, h, low, c = (get(k) for k in ("open", "high", "low", "close"))
            if all(isfinite(x) and x > 0 for x in (o,h,low,c)) and low <= min(o,c) <= max(o,c) <= h:
                out.append({"open":o,"high":h,"low":low,"close":c})
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            continue
    return out


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period: return None
    alpha=2.0/(period+1.0); value=mean(values[:period])
    for x in values[period:]: value=alpha*x+(1-alpha)*value
    return value


def _atr(rows: list[dict[str,float]], period: int=14) -> float:
    if len(rows)<period+1:return 0.0
    tr=[]
    for prev,cur in zip(rows[-period-1:-1],rows[-period:]):
        tr.append(max(cur["high"]-cur["low"],abs(cur["high"]-prev["close"]),abs(cur["low"]-prev["close"])))
    return mean(tr) if tr else 0.0


def _rsi(values: list[float], period: int=14) -> float | None:
    if len(values)<period+1:return None
    d=[values[i]-values[i-1] for i in range(1,len(values))]
    gains=[max(0,x) for x in d]; losses=[max(0,-x) for x in d]
    ag,al=mean(gains[:period]),mean(losses[:period])
    for g,l in zip(gains[period:],losses[period:]):
        ag=(ag*(period-1)+g)/period; al=(al*(period-1)+l)/period
    return 100.0 if al<=1e-12 and ag>0 else 50.0 if al<=1e-12 else 100-100/(1+ag/al)


def _score_motors(h1: list[dict], h4: list[dict], m15: list[dict],
                  snapshot: dict[str,Any]) -> dict[str,dict[str,Any]]:
    c1=[x["close"] for x in h1]; c4=[x["close"] for x in h4]; c15=[x["close"] for x in m15]
    scores: dict[str,dict[str,Any]]={}
    # 1. Trend: H4 regime plus H1 trigger.
    e20,e50=_ema(c1[-120:],20),_ema(c1[-200:],50)
    e20h4,e50h4=_ema(c4[-120:],20),_ema(c4[-200:],50)
    if len(c1)>=55 and len(c4)>=55 and e20 and e50 and e20h4 and e50h4:
        raw=(1 if e20>e50 else -1 if e20<e50 else 0)*.55+(1 if e20h4>e50h4 else -1 if e20h4<e50h4 else 0)*.45
        scores["USDJPY-TREND"]={"available":True,"score":round(raw,4),"reason":"EMA20/50 H1+H4"}
    else:scores["USDJPY-TREND"]={"available":False,"score":None,"reason":"H1_H4_HISTORY_INSUFFICIENT"}
    # 2. Breakout: completed H1 close outside previous 20-bar range.
    if len(h1)>=22:
        prior=h1[-21:-1]; last=h1[-1]
        scores["USDJPY-BREAKOUT"]={"available":True,"score":0.8 if last["close"]>max(x["high"] for x in prior) else -0.8 if last["close"]<min(x["low"] for x in prior) else 0.0,"reason":"CLOSED_H1_20_BAR_RANGE"}
    else:scores["USDJPY-BREAKOUT"]={"available":False,"score":None,"reason":"H1_HISTORY_INSUFFICIENT"}
    # 3. Mean reversion: continuous RSI/z-score pressure, no hard RSI veto.
    rsi=_rsi(c1); atr=_atr(h1); ema=_ema(c1[-100:],20)
    if rsi is not None and atr>0 and ema:
        z=(c1[-1]-ema)/atr
        score=max(-1.0,min(1.0,-(rsi-50)/30*.55-z/2*.45))
        scores["USDJPY-MEAN-REVERSION"]={"available":True,"score":round(score,4),"reason":"H1_RSI14_EMA20_ATR"}
    else:scores["USDJPY-MEAN-REVERSION"]={"available":False,"score":None,"reason":"H1_INDICATORS_INSUFFICIENT"}
    # 4. Momentum: 8-bar M15 and 4-bar H1 returns, normalized by ATR.
    atr15=_atr(m15)
    if len(m15)>=10 and len(h1)>=5 and atr15>0:
        momentum=.55*(c15[-1]-c15[-9])/max(atr15*2,1e-12)+.45*(c1[-1]-c1[-5])/max(atr,1e-12)
        scores["USDJPY-MOMENTUM"]={"available":True,"score":round(max(-1,min(1,momentum)),4),"reason":"M15_H1_ATR_NORMALIZED_MOMENTUM"}
    else:scores["USDJPY-MOMENTUM"]={"available":False,"score":None,"reason":"M15_H1_HISTORY_INSUFFICIENT"}
    # 5. Session breakout: current UTC session range context; no candle timestamp => unavailable.
    session=snapshot.get("session_context") if isinstance(snapshot.get("session_context"),dict) else {}
    if len(m15)>=24 and session.get("state")=="VALIDATED" and session.get("session_high") and session.get("session_low"):
        hi,lo=_v(session.get("session_high")),_v(session.get("session_low"))
        if hi and lo and hi>lo:
            close=c15[-1]; scores["USDJPY-SESSION-BREAKOUT"]={"available":True,"score":0.75 if close>hi else -0.75 if close<lo else 0.0,"reason":"VALIDATED_SESSION_RANGE"}
        else:scores["USDJPY-SESSION-BREAKOUT"]={"available":False,"score":None,"reason":"SESSION_RANGE_INVALID"}
    else:scores["USDJPY-SESSION-BREAKOUT"]={"available":False,"score":None,"reason":"VALIDATED_SESSION_RANGE_UNAVAILABLE"}
    # 6. Carry: only validated live rate differential; never infer or hardcode BoJ/Fed rates.
    rates=snapshot.get("rate_differentials") if isinstance(snapshot.get("rate_differentials"),dict) else {}
    carry=rates.get("USDJPY") if isinstance(rates.get("USDJPY"),dict) else {}
    differential=_v(carry.get("annualized_pct"))
    carry_ts=_v(carry.get("ts")); now_ms=_v(snapshot.get("now_ms"))
    carry_fresh=bool(carry_ts and now_ms and 0 <= now_ms-carry_ts <= 24*60*60_000)
    if differential is not None and carry.get("status")=="VALIDATED" and carry.get("source") and carry_fresh:
        # Positive USD-JPY differential favors long USDJPY carry, but is a slow macro bias.
        scores["USDJPY-CARRY"]={"available":True,"score":round(max(-.35,min(.35,differential/5)),4),"reason":"VALIDATED_USD_JPY_RATE_DIFFERENTIAL","source":carry.get("source")}
    else:scores["USDJPY-CARRY"]={"available":False,"score":None,"reason":"VALIDATED_USD_JPY_RATE_DIFFERENTIAL_UNAVAILABLE"}
    return scores


def _derive_session_context(market: Any, now_ms: int | None) -> dict[str,Any]:
    """Build session range using local exchange clocks, including DST changes."""
    if not now_ms:
        return {"state":"UNAVAILABLE","reason":"UTC_REFERENCE_TIME_UNAVAILABLE"}
    try:
        now_utc=datetime.fromtimestamp(now_ms/1000,timezone.utc)
        sessions=[
            ("NEW_YORK","America/New_York",8,17),
            ("LONDON","Europe/London",8,17),
            ("TOKYO","Asia/Tokyo",9,18),
        ]
        active=None
        for name, zone_name, start_hour, end_hour in sessions:
            zone=ZoneInfo(zone_name)
            local_now=now_utc.astimezone(zone)
            if start_hour <= local_now.hour < end_hour:
                active=(name,zone,start_hour,end_hour,local_now.date())
                break
        if not active:
            return {"state":"UNAVAILABLE","reason":"OUTSIDE_DEFINED_FX_SESSIONS"}
        name,zone,start_hour,end_hour,session_date=active
        rows=[]
        for bar in getattr(market,"m15",()) or ():
            raw=getattr(bar,"time",None)
            try:
                stamp=int(float(raw))
                if stamp < 100_000_000_000:
                    stamp*=1000
                bar_utc=datetime.fromtimestamp(stamp/1000,timezone.utc)
                local_bar=bar_utc.astimezone(zone)
                if (local_bar.date()==session_date
                        and start_hour <= local_bar.hour < end_hour
                        and stamp+15*60_000 <= now_ms):
                    high,low,close=float(bar.high),float(bar.low),float(bar.close)
                    if all(isfinite(x) and x>0 for x in (high,low,close)) and low<=close<=high:
                        rows.append((stamp,high,low,close))
            except (TypeError,ValueError,OverflowError,OSError,AttributeError):
                continue
        rows.sort()
        prior=rows[:-1]
        if len(prior)<8:
            return {"state":"UNAVAILABLE","reason":"INSUFFICIENT_CLOSED_SESSION_M15","session":name}
        return {"state":"VALIDATED","session":name,"session_high":max(x[1] for x in prior),
                "session_low":min(x[2] for x in prior),"source":"closed_M15_LOCAL_SESSION_RANGE",
                "timezone":zone.key,"bars":len(prior)}
    except Exception:
        return {"state":"UNAVAILABLE","reason":"SESSION_RANGE_CALCULATION_FAILED"}

def analyze_usdjpy(market: Any, snapshot: dict[str,Any] | None=None) -> dict[str,Any]:
    snapshot=snapshot if isinstance(snapshot,dict) else {}
    symbol=str(getattr(market,"symbol","")).upper().replace("/","")
    if symbol!=SYMBOL:return {"state":"UNSUPPORTED_SYMBOL","symbol":symbol,"motors":{},"signals":[],"execution_enabled":False}
    bid,ask=_v(getattr(market,"bid",None)),_v(getattr(market,"ask",None))
    quote_age=_v(getattr(market,"data_age_seconds",1e9))
    if bid is None or ask is None or bid<=0 or ask<=bid or quote_age is None or quote_age<0 or quote_age>90:
        return {"state":"WAIT","reason":"FRESH_VALID_BID_ASK_REQUIRED","motors":{},"signals":[],"execution_enabled":False}
    h1,h4,m15=_bars(getattr(market,"h1",())),_bars(getattr(market,"h4",())),_bars(getattr(market,"m15",()))
    session_snapshot=dict(snapshot)
    if not (isinstance(session_snapshot.get("session_context"),dict) and session_snapshot["session_context"].get("state")=="VALIDATED"):
        session_snapshot["session_context"]=_derive_session_context(market,_v(snapshot.get("now_ms")))
    motors=_score_motors(h1,h4,m15,session_snapshot)
    dxy=snapshot.get("dxy") if isinstance(snapshot.get("dxy"),dict) else {}
    now_ms=_v(snapshot.get("now_ms"))
    dxy_ts=_v(dxy.get("ts"))
    dxy_valid=bool(dxy.get("status")=="FRESH" and dxy.get("source") and dxy_ts
                    and now_ms and 0 <= now_ms-dxy_ts <= 60*60_000
                    and dxy.get("trend") in ("BUY","SELL","NEUTRAL"))
    dxy_adjustment=(0.12 if dxy.get("trend")=="BUY" else -0.12 if dxy.get("trend")=="SELL" else 0.0) if dxy_valid else 0.0
    if motors["USDJPY-TREND"].get("available"):
        motors["USDJPY-TREND"]["score"]=round(max(-1.0,min(1.0,float(motors["USDJPY-TREND"]["score"])+dxy_adjustment)),4)
        motors["USDJPY-TREND"]["dxy_context_adjustment"]=dxy_adjustment
    news=snapshot.get("news") if isinstance(snapshot.get("news"),dict) else {}
    news_events=[e for e in news.get("events",[]) if isinstance(e,dict) and str(e.get("currency","")).upper() in ("USD","JPY")] if isinstance(news.get("events"),list) else []
    macro_context={"dxy":{"state":"VALIDATED" if dxy_valid else "UNAVAILABLE","trend":dxy.get("trend") if dxy_valid else None,"soft_score_adjustment":dxy_adjustment,"source":dxy.get("source") if dxy_valid else None},
                   "news":{"state":news.get("status","UNAVAILABLE"),"relevant_event_count":len(news_events),"currencies":["USD","JPY"],"policy":"ADVISORY_ONLY_NO_BLACKOUT"},
                   "rate_differential":motors["USDJPY-CARRY"].get("reason"),"session":(session_snapshot.get("session_context") or {}).get("session","UNAVAILABLE")}
    signals=[]; price=ask
    pip_spread=(ask-bid)/PIP_SIZE
    for motor_id,item in motors.items():
        if not item.get("available"):continue
        score=float(item["score"])
        if abs(score)<0.22:continue
        direction="BUY" if score>0 else "SELL"
        source_bars=h1 if motor_id in ("USDJPY-TREND","USDJPY-BREAKOUT","USDJPY-MEAN-REVERSION","USDJPY-CARRY") else m15
        atr=_atr(source_bars)
        if atr<=0:continue
        entry=ask if direction=="BUY" else bid
        sign=1 if direction=="BUY" else -1
        stop_distance=max(1.5*atr, 3*PIP_SIZE)
        target_distance=max(1.35*stop_distance, 4*PIP_SIZE)
        signals.append({
            "symbol":SYMBOL,"engine":motor_id,"motor_id":motor_id,"cycle":"SWING" if motor_id in ("USDJPY-TREND","USDJPY-CARRY") else "SCALP",
            "direction":direction,"entry":round(entry,PRICE_DECIMALS),
            "stop_loss":round(entry-sign*stop_distance,PRICE_DECIMALS),
            "take_profits":[round(entry+sign*target_distance*k,PRICE_DECIMALS) for k in (1,1.7,2.4)],
            "expires_minutes":1440 if motor_id in ("USDJPY-TREND","USDJPY-CARRY") else 240,
            "score":round(2+3*abs(score),2),"engine_score_raw":round(score,4),
            "score_kind":"ENGINE_STRENGTH_UNCALIBRATED",
            "score_scale_max":5.0,
            "confidence_label":"قدرت موتور پژوهشی؛ احتمال برد کالیبره‌شده نیست",
            "cost_pips":round(pip_spread,2),"pip_size":PIP_SIZE,
            "price_decimals":PRICE_DECIMALS,"status":"ACTIVE","source":"USDJPY_SIX_MOTOR_RESEARCH",
            "rationale":[item.get("reason",""),f"امتیاز مستقل موتور: {score:+.2f}","pip=0.01؛ قیمت سه‌رقم اعشار"],
            "motor_marker":motor_id,"model_version":MODEL_VERSION,
            "risk_model":{"atr":round(atr,5),"pip_size":PIP_SIZE,"execution_enabled":False},
            "execution_enabled":False,
        })
    return {"state":"READY" if len(h1)>=55 and len(h4)>=55 else "PARTIAL",
            "symbol":SYMBOL,"model_version":MODEL_VERSION,"pip_size":PIP_SIZE,
            "price_decimals":PRICE_DECIMALS,"motors":motors,"macro_context":macro_context,"signals":signals,
            "history":{"M15":len(m15),"H1":len(h1),"H4":len(h4)},
            "data_policy":"NO_SYNTHETIC_QUOTES_OR_CANDLES; missing rates/session inputs stay unavailable",
            "execution_enabled":False}
