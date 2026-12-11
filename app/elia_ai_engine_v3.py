"""Elia Trade AI Engine v3 alpha.

Signal-only engine. It never places, modifies, or closes orders.
Probabilities emitted here are heuristic scores until calibrated on walk-forward data.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Optional, Literal, Sequence
from math import isfinite
from datetime import datetime, timezone

try:
    from quant_lab.pair_config import (MAX_QUOTE_AGE_SECONDS, CATASTROPHIC_SPREAD_MULTIPLIER, spread_cap_pips)
except ImportError:
    from .quant_lab.pair_config import (MAX_QUOTE_AGE_SECONDS, CATASTROPHIC_SPREAD_MULTIPLIER, spread_cap_pips)

Direction = Literal["BUY", "SELL", "WAIT"]
Horizon = Literal["SCALP", "SWING", "MULTI_DAY", "REVERSAL"]

@dataclass(frozen=True)
class Bar:
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None

@dataclass(frozen=True)
class MarketSnapshot:
    symbol: str
    bid: float
    ask: float
    m5: Sequence[Bar] = ()
    m15: Sequence[Bar] = ()
    h1: Sequence[Bar] = ()
    h4: Sequence[Bar] = ()
    d1: Sequence[Bar] = ()
    dxy_bias: Optional[float] = None       # -1..+1, measured/derived by data adapter
    news_risk: float = 0.0                 # 0..1
    event_minutes: Optional[int] = None
    data_age_seconds: float = 0.0
    source: str = "unknown"

@dataclass(frozen=True)
class AnalystForecast:
    """Independent language-model/analyst view, supplied from a separate analysis step."""
    direction: Direction
    horizon: Horizon
    confidence: float                 # 0..1; not a win probability
    rationale: str
    invalidation: str
    source: str = "chatgpt_analyst"
    as_of: str = ""

@dataclass
class Signal:
    symbol: str
    engine: Horizon
    direction: Direction
    entry: float
    stop_loss: Optional[float]
    take_profits: list[float]
    expires_minutes: int
    score: float
    confidence_label: str
    aligned_with_macro_trend: Optional[bool]
    rationale: list[str]
    invalidation: str
    alternative_scenario: str
    cost_pips: float
    status: str = "ACTIVE"

def _valid_bars(bars: Sequence[Bar], n: int = 30) -> bool:
    if len(bars) < n: return False
    for b in bars[-n:]:
        vals=(b.open,b.high,b.low,b.close)
        if not all(isfinite(x) and x>0 for x in vals): return False
        if b.high < max(b.open,b.close,b.low) or b.low > min(b.open,b.close,b.high): return False
    return True

def _ema(values: Sequence[float], period: int) -> float:
    k=2/(period+1); v=values[0]
    for x in values[1:]: v=x*k+v*(1-k)
    return v

def _atr(bars: Sequence[Bar], period: int=14) -> float:
    rows=bars[-(period+1):]
    trs=[]
    for i in range(1,len(rows)):
        p=rows[i-1].close; b=rows[i]
        trs.append(max(b.high-b.low,abs(b.high-p),abs(b.low-p)))
    return sum(trs)/len(trs) if trs else 0.0

def _rsi(bars: Sequence[Bar], period: int=14) -> float:
    """Wilder-smoothed RSI, calculated from closed bars only."""
    if len(bars) < period + 1: return 50.0
    diffs=[bars[i].close-bars[i-1].close for i in range(1,len(bars))]
    gains=[max(x,0.0) for x in diffs]; losses=[max(-x,0.0) for x in diffs]
    avg_gain=sum(gains[:period])/period; avg_loss=sum(losses[:period])/period
    for g,l in zip(gains[period:],losses[period:]):
        avg_gain=(avg_gain*(period-1)+g)/period
        avg_loss=(avg_loss*(period-1)+l)/period
    if avg_loss<=1e-15: return 100.0 if avg_gain>0 else 50.0
    rs=avg_gain/avg_loss
    return 100-100/(1+rs)

def _trend(bars: Sequence[Bar]) -> int:
    if not _valid_bars(bars): return 0
    c=[b.close for b in bars]
    fast=_ema(c[-80:],20); slow=_ema(c[-200:],50) if len(c)>=200 else _ema(c,50)
    slope=c[-1]-c[-6]
    return 1 if fast>slow and slope>0 else (-1 if fast<slow and slope<0 else 0)

def _pip(symbol: str) -> float:
    return 0.01 if "JPY" in symbol.upper() else 0.0001

def _cost_pips(s: MarketSnapshot) -> float:
    return max(0.0,(s.ask-s.bid)/_pip(s.symbol))

def _quality(s: MarketSnapshot) -> tuple[bool,list[str]]:
    """Only structural quote failures veto analysis; context risks stay advisory."""
    why=[]
    if (not isfinite(s.bid) or not isfinite(s.ask) or s.bid <= 0 or s.ask <= s.bid):
        why.append("قیمت Bid/Ask نامعتبر یا غیرمتناهی")
        return False, why
    if not isfinite(s.data_age_seconds) or s.data_age_seconds < 0:
        why.append("سن داده نامعتبر")
        return False, why
    if s.data_age_seconds > MAX_QUOTE_AGE_SECONDS:
        why.append("داده قیمت بیش از یک ساعت قدیمی است")
    cap = spread_cap_pips(s.symbol)
    spread = _cost_pips(s)
    if not isfinite(spread) or spread > cap * CATASTROPHIC_SPREAD_MULTIPLIER:
        why.append(f"اسپرد بحرانی: {spread:.2f} پیپ؛ سقف عادی {cap:.2f} پیپ")
    # News proximity/risk is intentionally not a hard veto. It is carried by
    # the news context and risk annotations in the adapter.
    return not why, why


def _choppiness(bars: Sequence[Bar], period: int = 14) -> float:
    """Choppiness Index: high values indicate range conditions."""
    if len(bars) < period + 1: return 50.0
    rows = bars[-(period + 1):]
    tr = [max(b.high-b.low, abs(b.high-rows[i-1].close), abs(b.low-rows[i-1].close))
          for i,b in enumerate(rows) if i > 0]
    span = max(b.high for b in rows[1:]) - min(b.low for b in rows[1:])
    if span <= 0: return 100.0
    from math import log10
    return max(0.0, min(100.0, 100.0*log10(sum(tr)/span)/log10(period)))

def _adx(bars: Sequence[Bar], period: int = 14) -> float:
    """Wilder-smoothed ADX (trend strength, not direction)."""
    if len(bars) < 2*period + 1: return 0.0
    plus=[]; minus=[]; trs=[]
    for a,b in zip(bars,bars[1:]):
        up,down=b.high-a.high,a.low-b.low
        plus.append(max(up,0.0) if up>down else 0.0)
        minus.append(max(down,0.0) if down>up else 0.0)
        trs.append(max(b.high-b.low,abs(b.high-a.close),abs(b.low-a.close)))
    tr_s=sum(trs[:period]); p_s=sum(plus[:period]); m_s=sum(minus[:period])
    dx_values=[]
    for i in range(period,len(trs)):
        if i>period-1:
            tr_s=tr_s-tr_s/period+trs[i]
            p_s=p_s-p_s/period+plus[i]
            m_s=m_s-m_s/period+minus[i]
        pdi=100*p_s/max(tr_s,1e-12); mdi=100*m_s/max(tr_s,1e-12)
        dx_values.append(100*abs(pdi-mdi)/max(pdi+mdi,1e-12))
    if len(dx_values)<period: return 0.0
    adx=sum(dx_values[:period])/period
    for dx in dx_values[period:]:
        adx=(adx*(period-1)+dx)/period
    return adx

def _efficiency_ratio(bars: Sequence[Bar], period: int = 10) -> float:
    if len(bars)<period+1: return 0.0
    c=[b.close for b in bars[-(period+1):]]
    noise=sum(abs(c[i]-c[i-1]) for i in range(1,len(c)))
    return abs(c[-1]-c[0])/noise if noise>0 else 0.0

def _kama_state(bars: Sequence[Bar]) -> int:
    """Adaptive KAMA slope direction; 1 up, -1 down, 0 neutral."""
    if len(bars)<30: return 0
    c=[b.close for b in bars]; kama=c[0]; values=[kama]
    for i in range(1,len(c)):
        start=max(0,i-10); change=abs(c[i]-c[start])
        noise=sum(abs(c[j]-c[j-1]) for j in range(start+1,i+1))
        er=change/noise if noise>0 else 0.0
        sc=(er*(2/3-2/31)+2/31)**2
        kama += sc*(c[i]-kama); values.append(kama)
    delta=values[-1]-values[-5]; scale=max(_atr(bars,14),1e-12)
    return 1 if delta>scale*0.08 else (-1 if delta< -scale*0.08 else 0)


def _ema_value(bars: Sequence[Bar], period: int) -> float:
    return _ema([b.close for b in bars], period) if bars else 0.0

def _extension_atr(bars: Sequence[Bar], period: int=20) -> float:
    """Distance of last close from EMA20 in ATR units; flags chasing."""
    atr=_atr(bars,14)
    if atr<=0 or len(bars)<period: return 0.0
    return abs(bars[-1].close-_ema_value(bars,period))/atr

def _volatility_ratio(bars: Sequence[Bar], period: int=14) -> float:
    """Current ATR relative to its recent baseline."""
    if len(bars)<period*3: return 1.0
    vals=[]
    for end in range(period, len(bars)+1):
        vals.append(_atr(bars[:end],period))
    base=vals[-(period*2):-period] if len(vals)>=period*2 else vals[:-1]
    avg=sum(base)/len(base) if base else 0.0
    return vals[-1]/avg if avg>0 else 1.0

def market_regime(bars: Sequence[Bar]) -> dict:
    if not _valid_bars(bars,30):
        return {"state":"UNKNOWN","adx":0.0,"chop":50.0,"efficiency":0.0,"kama":0}
    adx,chop,er=_adx(bars),_choppiness(bars),_efficiency_ratio(bars)
    kama=_kama_state(bars)
    if chop>=61.8 or (adx<16 and er<0.22): state="RANGE"
    elif adx>=22 and kama!=0 and er>=0.25: state="TREND_UP" if kama>0 else "TREND_DOWN"
    else: state="TRANSITION"
    return {"state":state,"adx":round(adx,1),"chop":round(chop,1),
            "efficiency":round(er,2),"kama":kama}

def scalp(s: MarketSnapshot) -> Optional[Signal]:
    """Counter-trend is allowed. Only local M5/M15 setup determines direction."""
    ok,blocked=_quality(s)
    if not ok or not _valid_bars(s.m5) or not _valid_bars(s.m15): return None
    bars=s.m5; last=bars[-1]; prev=bars[-2]
    regime5,regime15=market_regime(s.m5),market_regime(s.m15)
    atr=_atr(bars)
    if atr<=0: return None
    rsi=_rsi(bars)
    recent=bars[-8:-1]
    swing_low=min(x.low for x in recent); swing_high=max(x.high for x in recent)
    # Detect a local sweep/reclaim or a short impulse breakout.
    buy_sweep=last.low < swing_low and last.close > swing_low and last.close>last.open
    sell_sweep=last.high > swing_high and last.close < swing_high and last.close<last.open
    buy_impulse=last.close>prev.high and last.close>last.open and 42<=rsi<=72
    sell_impulse=last.close<prev.low and last.close<last.open and 28<=rsi<=58
    buy_score=(2.0 if buy_sweep else 0)+(1.5 if buy_impulse else 0)+(1 if 35<=rsi<=62 else 0)
    sell_score=(2.0 if sell_sweep else 0)+(1.5 if sell_impulse else 0)+(1 if 38<=rsi<=65 else 0)
    # A single ranging timeframe is not an automatic veto; a sweep/reclaim
    # remains valid in a range. Only a fully ranging, non-sweep setup is blocked.
    if regime5["state"]=="RANGE" and regime15["state"]=="RANGE" and not (buy_sweep or sell_sweep): return None
    if max(buy_score,sell_score)<2.5 or abs(buy_score-sell_score)<0.5: return None
    direction="BUY" if buy_score>sell_score else "SELL"
    score=max(buy_score,sell_score)
    entry=(s.ask if direction=="BUY" else s.bid)
    # Preserve a positive net reward/risk after spread: target >= 1.15R
    # and comfortably larger than transaction cost.
    sl_dist=max(atr*1.0, _pip(s.symbol)*4)
    # Require a more defensible gross reward/risk and enough room for spread.
    tp_dist=max(atr*1.30, _pip(s.symbol)*5.0, sl_dist*1.30,
                _cost_pips(s)*_pip(s.symbol)*3.0)
    if tp_dist <= _cost_pips(s)*_pip(s.symbol)*2.5: return None
    sl=entry-sl_dist if direction=="BUY" else entry+sl_dist
    tp=entry+tp_dist if direction=="BUY" else entry-tp_dist
    macro=_trend(s.h1) if _valid_bars(s.h1) else 0
    aligned=(macro==1 if direction=="BUY" else macro==-1) if macro else None
    why=["ستاپ محلی M5؛ روند بزرگ‌تر شرط اجباری نیست",
         "شناسایی sweep/reclaim یا شکست شتاب‌دار محلی",
         f"RSI محلی={rsi:.1f}",f"هزینه تقریبی={_cost_pips(s):.2f} پیپ"]
    why.append(f"رژیم M5/M15={regime5['state']}/{regime15['state']}؛ ADX={regime5['adx']}/{regime15['adx']}")
    if s.dxy_bias is not None and ((direction=="BUY" and s.dxy_bias>0.5) or (direction=="SELL" and s.dxy_bias< -0.5)):
        why.append("جهت DXY با معامله ناسازگار است؛ سیگنال با احتیاط ارزیابی شود")
    if aligned is False: why.append("معامله خلاف روند H1 است؛ به‌دلیل ساختار محلی رد نشده")
    return Signal(s.symbol,"SCALP",direction,entry,sl,[tp],60,score,
                  "نیازمند اعتبارسنجی" if score<4 else "ستاپ قوی‌تر؛ نه احتمال برد",
                  aligned,why,"شکست سطح ابطال ساختار M5 یا لمس SL",
                  "اگر قیمت سطح sweep را پس بگیرد/بشکند، سناریوی مخالف بررسی شود",
                  _cost_pips(s))

def _pullback_reclaim(bars: Sequence[Bar], direction: int) -> tuple[bool, dict]:
    """Require an H1 retracement into EMA20 followed by a closed-bar reclaim.

    direction=1 for BUY in an H4 uptrend; -1 for SELL in an H4 downtrend.
    A breakout without a prior pullback is intentionally not an entry trigger.
    """
    if direction not in (-1, 1) or len(bars) < 30:
        return False, {"reason": "INSUFFICIENT_BARS"}
    atr = _atr(bars, 14)
    ema20 = _ema_value(bars, 20)
    if atr <= 0 or ema20 <= 0:
        return False, {"reason": "ATR_OR_EMA_UNAVAILABLE"}
    last, prev = bars[-1], bars[-2]
    recent = bars[-6:-1]
    span = max(last.high - last.low, 1e-12)
    lower_wick = min(last.open, last.close) - last.low
    upper_wick = last.high - max(last.open, last.close)
    close_location = (last.close - last.low) / span
    if direction > 0:
        touched = min(x.low for x in recent) <= ema20 + 0.45 * atr
        reclaimed = last.close >= ema20 - 0.15 * atr
        trigger = (last.close > last.open and
                   (last.close > prev.high or
                    (last.close > prev.close and lower_wick / span >= 0.25 and close_location >= 0.65)))
    else:
        touched = max(x.high for x in recent) >= ema20 - 0.45 * atr
        reclaimed = last.close <= ema20 + 0.15 * atr
        trigger = (last.close < last.open and
                   (last.close < prev.low or
                    (last.close < prev.close and upper_wick / span >= 0.25 and close_location <= 0.35)))
    ok = bool(touched and reclaimed and trigger)
    return ok, {
        "ema20": round(ema20, 8), "atr": round(atr, 8),
        "distance_to_ema20_atr": round((last.close - ema20) / atr, 3),
        "pullback_zone_touched": bool(touched),
        "closed_candle_reclaim": bool(reclaimed),
        "rejection_or_structure_trigger": bool(trigger),
        "reason": "PULLBACK_RECLAIM_CONFIRMED" if ok else "WAIT_FOR_PULLBACK_RECLAIM",
    }


def _trend_continuation(bars: Sequence[Bar], direction: int,
                        max_extension: float = 1.8) -> tuple[bool, dict]:
    """Moderate continuation trigger: aligned trend + fresh closed-bar pressure, without demanding a perfect wick pattern."""
    if direction not in (-1, 1) or len(bars) < 30:
        return False, {"reason": "INSUFFICIENT_BARS"}
    atr = _atr(bars, 14)
    if atr <= 0:
        return False, {"reason": "ATR_UNAVAILABLE"}
    ema20 = _ema_value(bars, 20)
    last, prev = bars[-1], bars[-2]
    extension = abs((last.close - ema20) / atr)
    trend_ok = _trend(bars) == direction
    candle_ok = (last.close < last.open or last.close < prev.close) if direction < 0 else (last.close > last.open or last.close > prev.close)
    near_mean = extension <= max_extension
    ok = bool(trend_ok and candle_ok and near_mean)
    return ok, {"trend_aligned": trend_ok, "closed_bar_pressure": candle_ok,
                "ema20_distance_atr": round(extension, 3), "within_extension_limit": near_mean,
                "reason": "TREND_CONTINUATION_CONFIRMED" if ok else "WAIT_FOR_TREND_CONTINUATION"}


def swing(s: MarketSnapshot) -> Optional[Signal]:
    """H4 sets direction; H1 entry accepts a classic pullback/reclaim OR a measured trend continuation."""
    ok,_=_quality(s)
    if not ok or not _valid_bars(s.h1) or not _valid_bars(s.h4): return None
    h4_trend=_trend(s.h4)
    if h4_trend==0: return None
    h1_trend=_trend(s.h1)
    # H1 is the execution trigger for SWING: a clearly opposite H1 trend
    # remains a structural conflict. D1 opposition stays advisory only.
    if h1_trend == -h4_trend: return None
    r4=market_regime(s.h4)
    soft_risks=[]
    if r4["state"]=="RANGE": soft_risks.append("رژیم H4 رنج است؛ اطمینان کاهش یافت")
    if r4["kama"] not in (0,h4_trend): soft_risks.append("KAMA با جهت H4 هم‌سو نیست؛ اطمینان کاهش یافت")
    bars=s.h1
    pullback_ok,pullback_detail=_pullback_reclaim(bars,h4_trend)
    continuation_ok,continuation_detail=_trend_continuation(bars,h4_trend,1.8)
    if not pullback_ok and not continuation_ok: return None
    atr=_atr(bars); rsi=_rsi(bars)
    extension=_extension_atr(bars)
    vol_ratio=_volatility_ratio(bars)
    if atr<=0: return None
    if (h4_trend<0 and rsi<30) or (h4_trend>0 and rsi>70):
        soft_risks.append("RSI در ناحیه اشباع هم‌جهت؛ خطر ورود دیرهنگام")
    if extension>2.0: soft_risks.append("فاصله از EMA20 بیش از 2 ATR؛ خطر تعقیب قیمت")
    if vol_ratio>2.8: soft_risks.append("نوسان بسیار بالا؛ اندازه ریسک باید کاهش یابد")
    entry=s.ask if h4_trend>0 else s.bid
    sl_dist=max(1.8*atr,_pip(s.symbol)*12)
    tp_dist=max(2.4*atr,1.35*sl_dist,_pip(s.symbol)*18,
                _cost_pips(s)*_pip(s.symbol)*3.0)
    d="BUY" if h4_trend>0 else "SELL"
    d1_trend=_trend(s.d1) if _valid_bars(s.d1) else 0
    aligned=(d1_trend==h4_trend) if d1_trend else None
    trigger="پولبک و بازپس‌گیری EMA20" if pullback_ok else "ادامه روند با تأیید کندل بسته H1 و فاصله کنترل‌شده از EMA20"
    reasons=["جهت اصلی سوئینگ از H4 تعیین شد؛ ورود در جهت روند",
             "ماشه ورود: "+trigger,
             f"RSI وایلدر H1={rsi:.1f}",f"فاصله از EMA20={extension:.2f} ATR",
             f"نسبت نوسان={vol_ratio:.2f}",
             f"جزئیات پولبک: {pullback_detail}",
             f"جزئیات ادامه روند: {continuation_detail}",
             "RSI، امتداد قیمت و نوسان به‌صورت جریمه اطمینان لحاظ می‌شوند، نه veto",
             "حد ضرر و هدف بر پایه ATR، با لحاظ حداقل حاشیه هزینه"] + soft_risks
    if d1_trend and d1_trend!=h4_trend: reasons.append("D1 خلاف جهت H4 است؛ هشدار زمینه‌ای، نه رد خودکار سیگنال")
    score=max(1.0, 3.0 - 0.5*len(soft_risks))
    return Signal(s.symbol,"SWING",d,entry,entry-sl_dist if h4_trend>0 else entry+sl_dist,
        [entry+tp_dist if h4_trend>0 else entry-tp_dist],1440,score,"نیازمند آزمون زنده",
        aligned,reasons,"شکست ساختار H4 یا لمس حد ضرر",
        "اگر پولبک عمیق‌تر شود یا H4 تغییر رژیم دهد، سناریو باطل است",_cost_pips(s))


def multi_day(s: MarketSnapshot) -> Optional[Signal]:
    """D1 defines the multi-day trend; H4 confirms with pullback/reclaim or controlled continuation."""
    ok,_=_quality(s)
    if not ok or not _valid_bars(s.h4) or not _valid_bars(s.d1): return None
    h4,d1=_trend(s.h4),_trend(s.d1)
    r4,rd=market_regime(s.h4),market_regime(s.d1)
    if not d1 or h4!=d1: return None
    soft_risks=[]
    if r4["state"]=="RANGE" or rd["state"]=="RANGE":
        soft_risks.append("رژیم رنج در H4/D1؛ اطمینان کاهش یافت")
    if rd["kama"] not in (0,d1):
        soft_risks.append("KAMA روزانه با جهت روند هم‌سو نیست")
    pullback_ok,pullback_detail=_pullback_reclaim(s.h4,d1)
    continuation_ok,continuation_detail=_trend_continuation(s.h4,d1,2.0)
    if not pullback_ok and not continuation_ok: return None
    bars=s.d1; atr=_atr(bars); rsi=_rsi(bars)
    extension=_extension_atr(bars); vol_ratio=_volatility_ratio(bars)
    if (d1<0 and rsi<30) or (d1>0 and rsi>70):
        soft_risks.append("RSI روزانه در ناحیه اشباع هم‌جهت؛ خطر فرسودگی")
    if extension>2.0: soft_risks.append("فاصله روزانه از EMA20 بیش از 2 ATR")
    if vol_ratio>2.8: soft_risks.append("نوسان روزانه بسیار بالا؛ کاهش بودجه ریسک لازم است")
    d="BUY" if d1>0 else "SELL"; entry=s.ask if d1>0 else s.bid
    distances=[2.6*atr,3.8*atr,5.2*atr]
    tps=[entry+x if d1>0 else entry-x for x in distances]
    sl_dist=max(2.0*atr,_pip(s.symbol)*25)
    trigger="پولبک و reclaim در H4" if pullback_ok else "تداوم روند با کندل بسته H4 و فاصله کنترل‌شده از EMA20"
    return Signal(s.symbol,"MULTI_DAY",d,entry,
        entry-sl_dist if d1>0 else entry+sl_dist,tps,5*24*60,max(1.0,4.0-0.5*len(soft_risks)),
        "نیازمند کالیبراسیون؛ هدف‌ها تطبیقی",True,
        ["تأیید جهت در H4 و D1",
         "ورود چندروزه در جهت روند؛ "+trigger,
         f"RSI وایلدر D1={rsi:.1f}",f"فاصله از EMA20={extension:.2f} ATR",
         f"نسبت نوسان={vol_ratio:.2f}",
         f"جزئیات پولبک H4: {pullback_detail}",
         f"جزئیات ادامه روند H4: {continuation_detail}",
         "RSI، امتداد قیمت و نوسان به‌صورت جریمه اطمینان لحاظ می‌شوند، نه veto",
         "TPهای مرحله‌ای بر اساس ATR و حد ضرر تطبیقی"] + soft_risks,
        "ابطال ساختار D1 یا لمس SL","تغییر رژیم/شکست سطح کلیدی در جهت مخالف",
        _cost_pips(s))


def reversal(s: MarketSnapshot) -> Optional[Signal]:
    """Fourth engine: M15 liquidity sweep, reclaim and rejection wick."""
    ok, _ = _quality(s)
    if not ok or not _valid_bars(s.m15) or not _valid_bars(s.h1):
        return None
    bars = s.m15
    last = bars[-1]
    atr = _atr(bars)
    if not isfinite(atr) or atr <= 0:
        return None
    rsi = _rsi(bars)
    recent = bars[-9:-1]
    if len(recent) < 7:
        return None
    prior_low = min(x.low for x in recent)
    prior_high = max(x.high for x in recent)
    candle_range = max(last.high - last.low, _pip(s.symbol))
    lower_wick = min(last.open, last.close) - last.low
    upper_wick = last.high - max(last.open, last.close)
    buy = last.low < prior_low and last.close > prior_low and last.close > last.open and lower_wick / candle_range >= 0.30 and rsi <= 48
    sell = last.high > prior_high and last.close < prior_high and last.close < last.open and upper_wick / candle_range >= 0.30 and rsi >= 52
    if buy == sell:
        return None
    direction = "BUY" if buy else "SELL"
    entry = s.ask if buy else s.bid
    sl_distance = max(1.30 * atr, _pip(s.symbol) * 7)
    tp_distance = max(1.80 * atr, sl_distance * 1.35, _pip(s.symbol) * 10,
                      _cost_pips(s) * _pip(s.symbol) * 3.0)
    stop = entry - sl_distance if buy else entry + sl_distance
    target = entry + tp_distance if buy else entry - tp_distance
    h1_trend = _trend(s.h1)
    aligned = (h1_trend == 1 if buy else h1_trend == -1) if h1_trend else None
    return Signal(s.symbol, "REVERSAL", direction, entry, stop, [target], 240, 3.0,
        "ستاپ برگشت؛ امتیاز احتمال برد نیست", aligned,
        ["موتور چهارم: sweep/reclaim در M15", f"RSI M15={rsi:.1f}", "رد قیمت با سایه کندل تأیید شد"],
        "بازگشت و بسته‌شدن قیمت بیرون محدوده sweep یا لمس حد ضرر",
        "در صورت شکست پایدار سوی مخالف، سناریوی ادامه روند بررسی می‌شود", _cost_pips(s))


def predictive_brain(signals: Sequence[Signal], blocked: Optional[list[str]] = None) -> dict:
    """Transparent agreement layer; scores are never represented as probabilities."""
    if blocked:
        return {"state":"BLOCKED","direction":"WAIT","agreement":0.0,"probability":None,
                "label":"داده نامعتبر؛ پیش‌بینی مسدود شد","reasons":blocked}
    if not signals:
        return {"state":"WAIT","direction":"WAIT","agreement":0.0,"probability":None,
                "label":"هیچ موتور مستقلی ستاپ معتبر ندارد","reasons":["برای جلوگیری از پیش‌بینی ساختگی، فعلاً انتظار."]}
    buy = [x for x in signals if x.direction == "BUY"]
    sell = [x for x in signals if x.direction == "SELL"]
    side = "BUY" if len(buy) > len(sell) else "SELL" if len(sell) > len(buy) else "WAIT"
    raw_agreement = max(len(buy), len(sell)) / len(signals)
    enough_votes = len(signals) >= 2
    agreement = raw_agreement if enough_votes else 0.0
    consensus = enough_votes and side != "WAIT" and max(len(buy), len(sell)) >= 2 and agreement >= 0.66
    if not enough_votes:
        label = "فقط یک موتور فعال است؛ توافق چندموتوره قابل محاسبه نیست"
    elif consensus:
        label = "هم‌جهتی چند موتور؛ نه احتمال برد"
    else:
        label = "اختلاف موتورها؛ انتظار برای تأیید"
    return {"state":"CONSENSUS" if consensus else "MIXED",
            "direction":side if consensus else "WAIT","agreement":round(agreement,3),
            "raw_agreement":round(raw_agreement,3),"active_engine_count":len(signals),
            "agreement_basis":"active_signal_engines","probability":None,
            "label":label,
            "reasons":[f"{x.engine}: {x.direction} · امتیاز {x.score:g}" for x in signals],
            "next_step":"سناریوی مخالف و سطوح ابطال را پیش از هر تصمیم بررسی کنید."}

def analyst_overlay(s: MarketSnapshot, forecast: Optional[AnalystForecast]) -> dict:
    """Keep the assistant/LLM view independent; never silently blend it into signal scores."""
    if forecast is None:
        return {"available":False,"label":"تحلیل مستقل هوش مصنوعی هنوز دریافت نشده",
                "note":"برای تحلیل باید snapshot زنده و زمان‌دار بازار به مدل تحلیلی داده شود."}
    return {"available":True,**asdict(forecast),
            "note":"این دیدگاه مستقل است؛ confidence احتمال برد نیست و بدون کالیبراسیون نباید مبنای ورود باشد."}

def _engine_diagnostics(s: MarketSnapshot) -> dict:
    """Explain why each horizon is waiting; diagnostics never alter decisions."""
    ok, quality_reasons = _quality(s)
    if not ok:
        return {name: {"status": "BLOCKED", "reasons": list(quality_reasons)}
                for name in ("SCALP", "SWING", "MULTI_DAY", "REVERSAL")}
    out = {}
    if not _valid_bars(s.m5) or not _valid_bars(s.m15):
        out["SCALP"] = {"status":"WAIT","reasons":["برای اسکالپ حداقل ۳۰ کندل معتبر M5 و M15 لازم است."]}
    else:
        last, prev = s.m5[-1], s.m5[-2]
        rsi = _rsi(s.m5)
        recent = s.m5[-8:-1]
        low, high = min(x.low for x in recent), max(x.high for x in recent)
        sweep = (last.low < low and last.close > low and last.close > last.open) or (last.high > high and last.close < high and last.close < last.open)
        impulse = (last.close > prev.high and last.close > last.open and 42 <= rsi <= 72) or (last.close < prev.low and last.close < last.open and 28 <= rsi <= 58)
        if market_regime(s.m5)["state"] == "RANGE" and market_regime(s.m15)["state"] == "RANGE" and not sweep:
            why = ["هر دو تایم‌فریم کوتاه در رنج‌اند و sweep/reclaim معتبر دیده نشد."]
        elif not (sweep or impulse):
            why = ["شکست/بازپس‌گیری معتبر یا کندل شتاب‌دار در M5 تشکیل نشده است."]
        else:
            why = ["ساختار اولیه دیده شده، اما امتیاز/تأیید نهایی RSI و نسبت هزینه به هدف کافی نیست."]
        out["SCALP"] = {"status":"WAIT","reasons":why}
    if not _valid_bars(s.h1) or not _valid_bars(s.h4):
        out["SWING"] = {"status":"WAIT","reasons":["برای سوئینگ داده معتبر H1 و H4 کافی نیست."]}
    else:
        h1, h4 = _trend(s.h1), _trend(s.h4)
        r4 = market_regime(s.h4)
        why = []
        if h4 == 0: why.append("جهت روند H4 مشخص نیست.")
        if h1 == -h4 and h4 != 0: why.append("روند H1 با جهت اصلی H4 تعارض دارد.")
        if r4["state"] == "RANGE": why.append("رژیم H4 رنج است.")
        if not why: why.append("روند H4/H1 هم‌جهت است یا نیست؛ ماشه ادامه روند/پولبک، RSI و فاصله EMA20 را بررسی کن. اگر روند هم‌جهت باشد ولی کندل بسته تأیید ندهد، منتظر ماشه ورود بمان.")
        out["SWING"] = {"status":"WAIT","reasons":why}
    if not _valid_bars(s.h4) or not _valid_bars(s.d1):
        out["MULTI_DAY"] = {"status":"WAIT","reasons":["برای معامله چندروزه داده معتبر H4 و D1 کافی نیست."]}
    else:
        h4, d1 = _trend(s.h4), _trend(s.d1)
        why = []
        if not h4 or h4 != d1: why.append("جهت H4 و D1 هم‌سو نیست.")
        if market_regime(s.h4)["state"] == "RANGE" or market_regime(s.d1)["state"] == "RANGE":
            why.append("حداقل یکی از تایم‌فریم‌های H4/D1 در رژیم رنج است.")
        if not why: why.append("روند H4/D1 هم‌جهت است؛ منتظر کندل بسته تأییدکننده ادامه روند یا پولبک H4 هستیم، یا محدودیت RSI/امتداد/نوسان هنوز برقرار است.")
        out["MULTI_DAY"] = {"status":"WAIT","reasons":why}
    if not _valid_bars(s.m15) or not _valid_bars(s.h1):
        out["REVERSAL"] = {"status":"WAIT","reasons":["برای تشخیص برگشت، داده معتبر M15 و H1 کافی نیست."]}
    else:
        out["REVERSAL"] = {"status":"WAIT","reasons":["sweep/reclaim همراه با سایه رد قیمت و تأیید RSI هنوز کامل نشده است."]}
    return out


def analyze(s: MarketSnapshot, analyst: Optional[AnalystForecast]=None) -> dict:
    ok,blocked=_quality(s)
    if not ok:
        return {"symbol":s.symbol,"market_status":"WAIT","blocked_reasons":blocked,
                "signals":[],"engine_diagnostics":_engine_diagnostics(s),
                "predictive_brain":predictive_brain([], blocked),"analyst_forecast":analyst_overlay(s,analyst)}
    signals=[x for x in (scalp(s),swing(s),multi_day(s),reversal(s)) if x is not None]
    diagnostics=_engine_diagnostics(s)
    for signal in signals:
        diagnostics[signal.engine] = {"status":"SIGNAL","reasons":["ستاپ فنی معتبر تشکیل شد."]}
    return {"symbol":s.symbol,"as_of":datetime.now(timezone.utc).isoformat(),
            "market_status":"SIGNALS" if signals else "WAIT",
            "signals":[asdict(x) for x in signals],
            "engine_diagnostics":diagnostics,
            "predictive_brain":predictive_brain(signals),
            "market_regime":{"M5":market_regime(s.m5),"M15":market_regime(s.m15),"H1":market_regime(s.h1),"H4":market_regime(s.h4),"D1":market_regime(s.d1)},
            "analyst_forecast":analyst_overlay(s,analyst),
            "execution_enabled":False,
            "disclaimer":"Heuristic scores are not calibrated probabilities; validate with walk-forward tests."}
