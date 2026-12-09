"""Elia Trade AI Engine v3 alpha.

Signal-only engine. It never places, modifies, or closes orders.
Probabilities emitted here are heuristic scores until calibrated on walk-forward data.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Optional, Literal, Sequence
from math import isfinite
from datetime import datetime, timezone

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
    news_bias: Optional[float] = None          # -1..+1, pair-relative fundamental surprise
    news_reaction_bias: Optional[float] = None # -1..+1, measured post-release M5 reaction
    news_event_age_minutes: Optional[float] = None
    news_event_name: str = ""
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
    macro_alignment_score: Optional[float] = None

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
    why=[]
    if s.bid<=0 or s.ask<=s.bid: why.append("قیمت Bid/Ask نامعتبر")
    if s.data_age_seconds>90: why.append("داده قیمت قدیمی‌تر از ۹۰ ثانیه")
    # Economic releases are context, not a blanket blackout. A verified
    # event may create both a short-lived counter-move and a larger trend setup.
    # Freshness, spread, candle structure and each strategy's own trigger remain
    # the actual entry-quality gates.
    if _cost_pips(s)>2.5: why.append("اسپرد بیش از سقف محافظه‌کارانه ۲.۵ پیپ")
    return not why,why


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

def _post_news_impulse_direction(s: MarketSnapshot) -> int:
    """Return the verified post-release M15 impulse direction, or 0.

    A recent high-impact event is not a blackout. It becomes a directional
    context only when the first measured closed-M5 reaction agrees with a
    strong, closed M15 impulse. The scalp entry itself must then be a local
    M5 pullback trigger against that impulse.
    """
    age = s.news_event_age_minutes
    recent_event = ((age is not None and 0 <= age <= 60) if age is not None else
                    (bool(s.news_event_name) and s.news_reaction_bias is not None))
    if not recent_event or s.news_reaction_bias is None or not _valid_bars(s.m15, 30):
        return 0
    reaction_dir = 1 if s.news_reaction_bias > 0 else (-1 if s.news_reaction_bias < 0 else 0)
    if reaction_dir == 0:
        return 0
    # Search the latest three completed M15 candles; compare each body with
    # ATR calculated before that candle so the impulse cannot inflate its own baseline.
    for index in range(len(s.m15) - 1, max(0, len(s.m15) - 4), -1):
        history = s.m15[:index]
        baseline_atr = _atr(history, 14)
        candle = s.m15[index]
        body = candle.close - candle.open
        if baseline_atr <= 0 or abs(body) < max(1.25 * baseline_atr, _pip(s.symbol) * 8):
            continue
        direction = 1 if body > 0 else -1
        candle_range = max(candle.high - candle.low, _pip(s.symbol))
        close_location = ((candle.close - candle.low) / candle_range
                          if direction > 0 else
                          (candle.high - candle.close) / candle_range)
        if direction == reaction_dir and close_location >= 0.70:
            return direction
    return 0


def _scalp_scores(buy_sweep: bool, sell_sweep: bool, buy_impulse: bool,
                 sell_impulse: bool, rsi: float):
    """Keep RSI confirmation bands consistent with the trigger that fired."""
    buy_rsi_ok = (buy_impulse and 42 <= rsi <= 72) or (buy_sweep and 35 <= rsi <= 62)
    sell_rsi_ok = (sell_impulse and 28 <= rsi <= 58) or (sell_sweep and 38 <= rsi <= 65)
    buy_score = (2.0 if buy_sweep else 0.0) + (1.5 if buy_impulse else 0.0) + (1.0 if buy_rsi_ok else 0.0)
    sell_score = (2.0 if sell_sweep else 0.0) + (1.5 if sell_impulse else 0.0) + (1.0 if sell_rsi_ok else 0.0)
    return buy_score, sell_score


def _scalp_cost_metrics(atr: float, pip: float, cost_price: float):
    """Compute realistic stop/target distances and spread share of the target."""
    atr = max(float(atr or 0.0), float(pip))
    pip = float(pip)
    cost_price = max(0.0, float(cost_price or 0.0))
    sl_dist = max(atr * 1.0, pip * 4.0, cost_price * 1.5)
    tp_dist = max(atr * 1.30, pip * 5.0, sl_dist * 1.30)
    return sl_dist, tp_dist, cost_price / max(tp_dist, pip)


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
    buy_score, sell_score = _scalp_scores(buy_sweep, sell_sweep, buy_impulse, sell_impulse, rsi)
    # A single ranging timeframe is not an automatic veto; a sweep/reclaim
    # remains valid in a range. Only a fully ranging, non-sweep setup is blocked.
    if regime5["state"]=="RANGE" and regime15["state"]=="RANGE" and not (buy_sweep or sell_sweep): return None
    if max(buy_score,sell_score)<2.5 or abs(buy_score-sell_score)<0.5: return None
    direction="BUY" if buy_score>sell_score else "SELL"
    score=max(buy_score,sell_score)
    post_news_impulse = _post_news_impulse_direction(s)
    if post_news_impulse:
        # After a confirmed news impulse, only the counter-direction M5
        # pullback scalp is eligible; continuation belongs to swing engines.
        expected_pullback = "SELL" if post_news_impulse > 0 else "BUY"
        if direction != expected_pullback:
            return None
    entry=(s.ask if direction=="BUY" else s.bid)
    # Preserve a positive net reward/risk after spread: target >= 1.15R
    # and comfortably larger than transaction cost.
    pip = _pip(s.symbol)
    cost_price = _cost_pips(s) * pip
    sl_dist, tp_dist, cost_ratio = _scalp_cost_metrics(atr, pip, cost_price)
    # Reject only when transaction cost genuinely consumes too much of the
    # attainable target; do not make the target 3x spread and then test a
    # condition that can never be true.
    if cost_ratio > 0.35: return None
    sl=entry-sl_dist if direction=="BUY" else entry+sl_dist
    tp=entry+tp_dist if direction=="BUY" else entry-tp_dist
    macro=_trend(s.h1) if _valid_bars(s.h1) else 0
    aligned=(macro==1 if direction=="BUY" else macro==-1) if macro else None
    why=["ستاپ محلی M5؛ روند بزرگ‌تر شرط اجباری نیست",
         "شناسایی sweep/reclaim یا شکست شتاب‌دار محلی",
         f"RSI محلی={rsi:.1f}",f"هزینه تقریبی={_cost_pips(s):.2f} پیپ"]
    if post_news_impulse:
        impulse_label = "صعودی" if post_news_impulse > 0 else "نزولی"
        why.append(f"پولبک خلاف جهت حرکت شدید {impulse_label} پس از خبر؛ اعتبار اسکالپ حداکثر ۱۵ دقیقه")
    why.append(f"رژیم M5/M15={regime5['state']}/{regime15['state']}؛ ADX={regime5['adx']}/{regime15['adx']}")
    # dxy_bias is expressed in the traded pair's direction:
    # +1 means a weaker USD / supportive for EURUSD and GBPUSD longs.
    if s.dxy_bias is not None and ((direction=="BUY" and s.dxy_bias < -0.5) or
                                   (direction=="SELL" and s.dxy_bias > 0.5)):
        why.append("جهت DXY با معامله ناسازگار است؛ سیگنال با احتیاط ارزیابی شود")
    if aligned is False: why.append("معامله خلاف روند H1 است؛ به‌دلیل ساختار محلی رد نشده")
    return Signal(s.symbol,"SCALP",direction,entry,sl,[tp],15,score,
                  "نیازمند اعتبارسنجی" if score<4 else "ستاپ قوی‌تر؛ اعتبار زمانی حداکثر ۱۵ دقیقه، نه احتمال برد",
                  aligned,why,"شکست سطح ابطال ساختار M5 یا لمس SL",
                  "اگر قیمت سطح sweep را پس بگیرد/بشکند، سناریوی مخالف بررسی شود",
                  _cost_pips(s))

def _pullback_resumption_trigger(bars: Sequence[Bar], direction: int) -> bool:
    """Closed M15 break in the H4 direction after an H1 counter-trend pullback."""
    if direction not in (-1, 1) or not _valid_bars(bars):
        return False
    last, previous = bars[-1], bars[-2]
    if direction < 0:
        return last.close < last.open and last.close < previous.low
    return last.close > last.open and last.close > previous.high


def _confirmed_macro_direction(s: MarketSnapshot) -> int:
    """A directional post-release override requires all three independent inputs."""
    values = (s.dxy_bias, s.news_bias, s.news_reaction_bias)
    if any(value is None for value in values):
        return 0
    signs = [1 if float(value) > 0 else (-1 if float(value) < 0 else 0)
             for value in values]
    if signs[0] != 0 and signs[0] == signs[1] == signs[2]:
        return signs[0]
    return 0


def swing(s: MarketSnapshot) -> Optional[Signal]:
    """H4 or fully verified post-release context sets swing bias; H1/M15 confirm entry."""
    ok,_=_quality(s)
    if not ok or not _valid_bars(s.h1) or not _valid_bars(s.h4): return None
    h1_trend,h4_trend=_trend(s.h1),_trend(s.h4)
    r1,r4=market_regime(s.h1),market_regime(s.h4)
    macro_direction = _confirmed_macro_direction(s)
    post_news_impulse = _post_news_impulse_direction(s)
    macro_override = macro_direction != 0 and macro_direction == post_news_impulse
    swing_direction = macro_direction if macro_override else h4_trend
    # H4 normally sets swing direction. A verified post-release DXY + event
    # surprise + first closed-M5 reaction may temporarily lead H4, but an
    # opposite H1 pullback must end with a closed M15 break before entry.
    if swing_direction==0: return None
    if r4["state"]=="RANGE": return None
    if not macro_override and r4["kama"] not in (0,swing_direction): return None
    h1_countertrend = h1_trend == -swing_direction or r1["kama"] == -swing_direction
    pullback_resumed = (_pullback_resumption_trigger(s.m15, swing_direction)
                        if h1_countertrend or macro_override else False)
    if h1_countertrend and not pullback_resumed: return None
    if not macro_override and not h1_countertrend and r1["kama"] not in (0,swing_direction): return None
    bars=s.h1
    last,previous=bars[-1],bars[-2]
    h1_breakout=(last.close>last.open and last.close>previous.high) if swing_direction>0 else (last.close<last.open and last.close<previous.low)
    # A neutral H1 is acceptable only after a closed-candle trigger.
    if h1_trend==0 and not h1_breakout and not pullback_resumed: return None
    if r1["state"]=="RANGE" and not h1_breakout and not pullback_resumed: return None
    atr=_atr(bars); rsi=_rsi(bars)
    extension=_extension_atr(bars)
    vol_ratio=_volatility_ratio(bars)
    if atr<=0: return None
    # Retain exhaustion protection, especially against late oversold SELLs.
    if (swing_direction>0 and rsi>76) or (swing_direction<0 and rsi<24): return None
    if extension>2.0 or vol_ratio>2.8: return None
    entry=s.ask if swing_direction>0 else s.bid
    sl_dist=max(1.8*atr,_pip(s.symbol)*12)
    tp_dist=max(2.4*atr,_pip(s.symbol)*18)
    d="BUY" if swing_direction>0 else "SELL"
    d1_trend=_trend(s.d1) if _valid_bars(s.d1) else 0
    aligned=(d1_trend==swing_direction) if d1_trend else None
    reasons=["جهت سوئینگ از H4 یا زمینه تأییدشده پس از خبر تعیین شد؛ H1/M15 ماشه ورود را می‌سازند",
             f"RSI وایلدر H1={rsi:.1f}",f"فاصله از EMA20={extension:.2f} ATR",
             f"نسبت نوسان={vol_ratio:.2f}","فیلتر جلوگیری از ورود دیرهنگام",
             "حد ضرر و هدف بر پایه ATR با نسبت سود به زیان مناسب"]
    if macro_override: reasons.append("جهت پس از خبر با DXY، غافلگیری واقعی و اولین کندل کامل M5 هم‌سو بود؛ M15 ماشه ادامه حرکت را تأیید کرد")
    if h1_countertrend: reasons.append("H1 در پولبک خلاف جهت سوئینگ بود؛ شکست کندل بسته‌شده M15 بازگشت به جهت اصلی را تأیید کرد")
    elif h1_trend==0: reasons.append("H1 خنثی بود؛ کندل بسته‌شده شکست/بازپس‌گیری ورود را تأیید کرد")
    if d1_trend and d1_trend!=swing_direction: reasons.append("D1 خلاف جهت سوئینگ است؛ هشدار زمینه‌ای، نه رد خودکار سیگنال")
    return Signal(s.symbol,"SWING",d,entry,entry-sl_dist if swing_direction>0 else entry+sl_dist,
        [entry+tp_dist if swing_direction>0 else entry-tp_dist],1440,3.0,"نیازمند آزمون زنده",
        aligned,reasons,"شکست ساختار H4 یا لمس حد ضرر",
        "تغییر رژیم به رنج/خلاف جهت",_cost_pips(s))

def multi_day(s: MarketSnapshot) -> Optional[Signal]:
    ok,_=_quality(s)
    if not ok or not _valid_bars(s.h4) or not _valid_bars(s.d1): return None
    h4,d1=_trend(s.h4),_trend(s.d1)
    r4,rd=market_regime(s.h4),market_regime(s.d1)
    if not h4 or h4!=d1: return None
    if r4["state"]=="RANGE" or rd["state"]=="RANGE": return None
    if rd["kama"] not in (0,d1): return None
    bars=s.d1; atr=_atr(bars); rsi=_rsi(bars)
    extension=_extension_atr(bars); vol_ratio=_volatility_ratio(bars)
    if (h4>0 and rsi>78) or (h4<0 and rsi<22): return None
    if extension>2.5 or vol_ratio>3.0: return None
    d="BUY" if h4>0 else "SELL"; entry=s.ask if h4>0 else s.bid
    # Adaptive targets: never hard-code 300 pips.
    # First target must not be below the structural stop distance.
    # Staggered targets are volatility-adaptive, not fixed pip promises.
    distances=[2.6*atr,3.8*atr,5.2*atr]
    tps=[entry+x if h4>0 else entry-x for x in distances]
    sl_dist=max(2.0*atr,_pip(s.symbol)*25)
    return Signal(s.symbol,"MULTI_DAY",d,entry,
        entry-sl_dist if h4>0 else entry+sl_dist,tps,5*24*60,4.0,
        "نیازمند کالیبراسیون؛ هدف‌ها تطبیقی",True,
        ["تأیید جهت در H4 و D1",f"RSI وایلدر D1={rsi:.1f}",f"فاصله از EMA20={extension:.2f} ATR",f"نسبت نوسان={vol_ratio:.2f}",
         "TPهای مرحله‌ای بر اساس ATR؛ ۳۰۰ پیپ فقط در صورت توجیه دامنه بازار"],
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
        buy_sweep = last.low < low and last.close > low and last.close > last.open
        sell_sweep = last.high > high and last.close < high and last.close < last.open
        buy_impulse = last.close > prev.high and last.close > last.open and 42 <= rsi <= 72
        sell_impulse = last.close < prev.low and last.close < last.open and 28 <= rsi <= 58
        sweep = buy_sweep or sell_sweep
        impulse = buy_impulse or sell_impulse
        buy_score, sell_score = _scalp_scores(buy_sweep, sell_sweep, buy_impulse, sell_impulse, rsi)
        pip = _pip(s.symbol)
        cost_price = _cost_pips(s) * pip
        scalp_sl, scalp_tp, cost_ratio = _scalp_cost_metrics(_atr(s.m5), pip, cost_price)
        if market_regime(s.m5)["state"] == "RANGE" and market_regime(s.m15)["state"] == "RANGE" and not sweep:
            why = ["هر دو تایم‌فریم کوتاه در رنج‌اند و sweep/reclaim معتبر دیده نشد."]
        elif not (sweep or impulse):
            why = ["شکست/بازپس‌گیری معتبر یا کندل شتاب‌دار در M5 تشکیل نشده است."]
        elif max(buy_score, sell_score) < 2.5:
            why = [f"محرک اولیه وجود دارد، اما امتیاز {max(buy_score, sell_score):.2f} کمتر از 2.50 است؛ RSI={rsi:.1f}."]
        elif abs(buy_score - sell_score) < 0.5:
            why = [f"امتیاز خرید و فروش نزدیک است؛ اختلاف {abs(buy_score-sell_score):.2f} کمتر از 0.50."]
        elif cost_ratio > 0.35:
            why = [f"هزینه معامله {cost_ratio*100:.1f}% فاصله هدف است؛ سقف مجاز 35%."]
        else:
            why = ["ستاپ اولیه عبور کرده؛ تأیید نهایی یا محدودیت دیگری مانع صدور شده است."]
        out["SCALP"] = {"status":"WAIT","reasons":why,"facts":{
            "rsi_m5":round(rsi,1),"regime_m5":market_regime(s.m5),
            "regime_m15":market_regime(s.m15),"sweep_reclaim":bool(sweep),
            "impulse_break":bool(impulse),"buy_score":round(buy_score,2),
            "sell_score":round(sell_score,2),"score_gap":round(abs(buy_score-sell_score),2),
            "atr_pips":round(_atr(s.m5)/pip,2),
            "stop_distance_pips":round(scalp_sl/pip,2),
            "target_distance_pips":round(scalp_tp/pip,2),
            "cost_to_target_pct":round(cost_ratio*100,1),"cost_filter_pass":cost_ratio<=0.35,
            "spread_pips":round(_cost_pips(s),2),
            "quote_age_seconds":round(s.data_age_seconds,1),
            "post_news_impulse_direction":_post_news_impulse_direction(s),
            "event_minutes":s.event_minutes,
            "news_event_age_minutes":s.news_event_age_minutes,
            "required":"sweep/reclaim یا impulse معتبر؛ خبر قفل زمانی ندارد و در صورت حرکت شدید، فقط پولبک خلاف جهت برای اسکالپ بررسی می‌شود"
        }}
    if not _valid_bars(s.h1) or not _valid_bars(s.h4):
        out["SWING"] = {"status":"WAIT","reasons":["برای سوئینگ داده معتبر H1 و H4 کافی نیست."]}
    else:
        h1, h4 = _trend(s.h1), _trend(s.h4)
        r4 = market_regime(s.h4)
        why = []
        if h4 == 0: why.append("جهت روند H4 مشخص نیست.")
        if h1 == -h4 and h4 != 0: why.append("روند H1 با جهت اصلی H4 تعارض دارد.")
        if r4["state"] == "RANGE": why.append("رژیم H4 رنج است.")
        if not why: why.append("ماشه ورود H1، پولبک و محدودیت فرسودگی/امتداد هنوز هم‌زمان تأیید نشده‌اند.")
        out["SWING"] = {"status":"WAIT","reasons":why,"facts":{
            "h1_trend":h1,"h4_trend":h4,"h4_regime":r4,
            "h1_regime":market_regime(s.h1),"spread_pips":round(_cost_pips(s),2),
            "quote_age_seconds":round(s.data_age_seconds,1),
            "required":"روند H4 مشخص، تعارض H1 رفع، رژیم H4 غیررنج، ماشه کندل H1 و فیلتر فرسودگی"
        }}
    if not _valid_bars(s.h4) or not _valid_bars(s.d1):
        out["MULTI_DAY"] = {"status":"WAIT","reasons":["برای معامله چندروزه داده معتبر H4 و D1 کافی نیست."]}
    else:
        h4, d1 = _trend(s.h4), _trend(s.d1)
        why = []
        if not h4 or h4 != d1: why.append("جهت H4 و D1 هم‌سو نیست.")
        if market_regime(s.h4)["state"] == "RANGE" or market_regime(s.d1)["state"] == "RANGE":
            why.append("حداقل یکی از تایم‌فریم‌های H4/D1 در رژیم رنج است.")
        if not why: why.append("فیلترهای امتداد، نوسان یا فرسودگی روند مانع ورود شده‌اند.")
        out["MULTI_DAY"] = {"status":"WAIT","reasons":why,"facts":{
            "h4_trend":h4,"d1_trend":d1,"h4_regime":market_regime(s.h4),
            "d1_regime":market_regime(s.d1),"spread_pips":round(_cost_pips(s),2),
            "quote_age_seconds":round(s.data_age_seconds,1),
            "required":"هم‌جهتی H4/D1، هر دو غیررنج، بدون فرسودگی یا نوسان غیرعادی"
        }}
    if not _valid_bars(s.m15) or not _valid_bars(s.h1):
        out["REVERSAL"] = {"status":"WAIT","reasons":["برای تشخیص برگشت، داده معتبر M15 و H1 کافی نیست."]}
    else:
        out["REVERSAL"] = {"status":"WAIT","reasons":["sweep/reclaim همراه با سایه رد قیمت و تأیید RSI هنوز کامل نشده است."]}
    return out


def _apply_macro_context(signals: Sequence[Signal], s: MarketSnapshot) -> None:
    """Let DXY, event surprise and measured price reaction inform—not veto—setups."""
    components = []
    if s.dxy_bias is not None:
        components.append(("DXY", max(-1.0, min(1.0, float(s.dxy_bias))), 0.35))
    if s.news_bias is not None:
        components.append(("خبر/غافلگیری بنیادی", max(-1.0, min(1.0, float(s.news_bias))), 0.40))
    if s.news_reaction_bias is not None:
        components.append(("واکنش بسته‌شده M5", max(-1.0, min(1.0, float(s.news_reaction_bias))), 0.25))
    if s.event_minutes is not None and 0 <= s.event_minutes <= 30:
        for signal in signals:
            signal.rationale.append(
                f"هشدار احتیاط: خبر پراثر تا {s.event_minutes} دقیقه دیگر منتشر می‌شود؛ قفل زمانی صدور سیگنال اعمال نمی‌شود."
            )
    if not components:
        return
    total_weight = sum(weight for _, _, weight in components)
    context_bias = sum(value * weight for _, value, weight in components) / total_weight
    for signal in signals:
        side = 1.0 if signal.direction == "BUY" else -1.0
        alignment = side * context_bias
        signal.macro_alignment_score = round(alignment, 3)
        # A modest score adjustment makes macro context consequential without
        # suppressing valid local pullback scalps against the larger impulse.
        signal.score = round(max(0.0, signal.score + 0.35 * alignment), 3)
        if alignment >= 0.35:
            signal.rationale.append("DXY/خبر و واکنش قیمت با جهت این ستاپ هم‌سو هستند.")
        elif alignment <= -0.35:
            signal.rationale.append("این ستاپ خلاف جهت زمینه کلان/واکنش خبر است؛ فقط به‌عنوان اصلاح کوتاه‌مدت معتبر است و باید ماشه محلی مستقل داشته باشد.")
        else:
            signal.rationale.append("زمینه کلان ترکیبی/خنثی است؛ تصمیم ورود بر اساس ساختار و ماشه همین افق زمانی است.")
        if s.news_event_name:
            age = f"{s.news_event_age_minutes:.0f} دقیقه" if s.news_event_age_minutes is not None else "نامشخص"
            signal.rationale.append(f"رویداد اخیر: {s.news_event_name}؛ سن رویداد: {age}.")


def analyze(s: MarketSnapshot, analyst: Optional[AnalystForecast]=None) -> dict:
    ok,blocked=_quality(s)
    if not ok:
        return {"symbol":s.symbol,"market_status":"WAIT","blocked_reasons":blocked,
                "signals":[],"engine_diagnostics":_engine_diagnostics(s),
                "predictive_brain":predictive_brain([], blocked),"analyst_forecast":analyst_overlay(s,analyst)}
    signals=[x for x in (scalp(s),swing(s),multi_day(s),reversal(s)) if x is not None]
    _apply_macro_context(signals, s)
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
