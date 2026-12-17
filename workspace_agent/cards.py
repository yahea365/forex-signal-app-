"""Four independent Workspace Agent research cards; never emit trade orders."""
from __future__ import annotations

from statistics import mean
from typing import Any
import hashlib

CARD_TYPES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
SYMBOL_PIPS = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    result = mean(values[:period])
    for value in values[period:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def _atr(bars: list[dict[str, Any]], period: int = 14) -> float | None:
    if len(bars) <= period:
        return None
    ranges = []
    for i in range(1, len(bars)):
        row, previous = bars[i], bars[i - 1]["close"]
        ranges.append(max(row["high"] - row["low"],
                          abs(row["high"] - previous),
                          abs(row["low"] - previous)))
    return mean(ranges[-period:])


def _rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(0.0, x) for x in changes[-period:]]
    losses = [max(0.0, -x) for x in changes[-period:]]
    up, down = mean(gains), mean(losses)
    if down == 0:
        return 100.0 if up else 50.0
    return 100.0 - 100.0 / (1.0 + up / down)


def _card(symbol: str, kind: str, status: str, facts: dict) -> dict:
    return {
        "card_type": kind,
        "brand": "ELIA WORKSPACE AGENT",
        "symbol": symbol,
        "status": status,
        "evidence_state": "RESEARCH_ONLY",
        "decision": "OBSERVE_ONLY",
        "execution_enabled": False,
        "facts": facts,
    }


def _context_facts(context: dict[str, Any] | None) -> dict[str, Any]:
    context = context if isinstance(context, dict) else {}
    dxy = context.get("dxy") if isinstance(context.get("dxy"), dict) else {}
    news = context.get("news") if isinstance(context.get("news"), dict) else {}
    macro = context.get("economic_indicators") if isinstance(context.get("economic_indicators"), dict) else {}

    def compact(source: dict[str, Any]) -> list[dict[str, Any]]:
        events = source.get("events") if isinstance(source.get("events"), list) else []
        result = []
        for event in events[:3]:
            if not isinstance(event, dict):
                continue
            impact = str(event.get("impact") or event.get("importance") or "").upper()
            if impact != "HIGH":
                continue
            result.append({
                "name": event.get("name") or event.get("eventName"),
                "currency": event.get("currency"),
                "impact": impact,
                "event_at_ms": event.get("event_at_ms") or event.get("eventAtMs"),
                "actual": event.get("actual"),
                "forecast": event.get("forecast"),
                "previous": event.get("previous"),
                "unit": event.get("unit"),
            })
        return result

    return {
        "dxy_status": dxy.get("status", "unknown"),
        "dxy_value": dxy.get("value") or dxy.get("price") or dxy.get("close"),
        "dxy_source": dxy.get("source"),
        "high_impact_news": compact(news),
        "high_impact_indicators": compact(macro),
        "news_status": news.get("status", "unknown"),
        "economic_indicators_status": macro.get("status", "unknown"),
    }


def _turning_candidate(symbol: str, h1: list[dict], m15: list[dict]) -> dict | None:
    """Emit a graded, non-executable demo candidate from partial but valid evidence.

    This intentionally relaxes the former all-or-nothing reversal conjunction:
    proximity, RSI, candle rejection and M15 momentum contribute independently.
    Candidates remain research/demo observations, never orders or validated advice.
    """
    if len(h1) < 30 or len(m15) < 21:
        return None
    h1_close = [float(x["close"]) for x in h1]
    h1_rsi = _rsi(h1_close)
    atr = _atr(h1)
    if h1_rsi is None or atr is None or atr <= 0:
        return None

    last = h1[-1]
    candle_range = float(last["high"]) - float(last["low"])
    if candle_range <= 0:
        return None
    price = float(last["close"])
    prior = h1[-30:-1]
    prior_lows = [float(x["low"]) for x in prior]
    prior_highs = [float(x["high"]) for x in prior]
    if not prior_lows or not prior_highs:
        return None

    low_zone = min(prior_lows) + 0.60 * atr
    high_zone = max(prior_highs) - 0.60 * atr
    near_low = price <= low_zone
    near_high = price >= high_zone
    bullish_rejection = (
        float(last["close"]) > float(last["open"])
        and price >= float(last["low"]) + 0.60 * candle_range
    )
    bearish_rejection = (
        float(last["close"]) < float(last["open"])
        and price <= float(last["low"]) + 0.40 * candle_range
    )

    m15_close = [float(x["close"]) for x in m15]
    fast, slow = _ema(m15_close, 8), _ema(m15_close, 21)
    if fast is None or slow is None:
        return None

    buy_score = (
        (25 if h1_rsi <= 35 else 15 if h1_rsi <= 42 else 0)
        + (25 if near_low else 0)
        + (20 if bullish_rejection else 0)
        + (20 if fast > slow else 0)
        + (10 if price > float(last["open"]) else 0)
    )
    sell_score = (
        (25 if h1_rsi >= 65 else 15 if h1_rsi >= 58 else 0)
        + (25 if near_high else 0)
        + (20 if bearish_rejection else 0)
        + (20 if fast < slow else 0)
        + (10 if price < float(last["open"]) else 0)
    )

    # A direction needs at least one location/extreme clue; momentum alone is not enough.
    buy_eligible = h1_rsi <= 45 or near_low or bullish_rejection
    sell_eligible = h1_rsi >= 55 or near_high or bearish_rejection
    choices = []
    if buy_eligible:
        choices.append(("BUY", buy_score, float(last["low"])))
    if sell_eligible:
        choices.append(("SELL", sell_score, float(last["high"])))
    if not choices:
        return None
    direction, score, extreme = max(choices, key=lambda item: item[1])
    if score < 40:
        return None

    tier = "STRONG" if score >= 80 else "VALID" if score >= 60 else "FORMING"
    tier_index = {"STRONG": 1, "VALID": 2, "FORMING": 3}[tier]
    entry = price
    stop = extreme - (0.5 * atr) if direction == "BUY" else extreme + (0.5 * atr)
    risk = abs(entry - stop)
    if risk <= 0:
        return None
    sign = 1 if direction == "BUY" else -1
    zone_step = SYMBOL_PIPS[symbol] * 5
    zone_key = round(extreme / zone_step) * zone_step
    import hashlib
    candidate_id = "type4:" + hashlib.sha256(
        f"{symbol}:{direction}:{zone_key:.8f}:{tier}".encode()
    ).hexdigest()[:24]
    return {
        "candidate_id": candidate_id,
        "source_candle_ts": int(last.get("ts") or 0),
        "label": "RESEARCH_ONLY_UNVALIDATED_CANDIDATE",
        "signal_type": "TYPE_4_BOTTOM_BUY_OR_TOP_SELL",
        "direction": direction,
        "entry": entry,
        "stop_loss": stop,
        "take_profits": [entry + sign * risk * multiple for multiple in (1, 2, 3)],
        "risk_distance": risk,
        "reward_risk": [1, 2, 3],
        "tier": tier,
        "tier_index": tier_index,
        "score": score,
        "evidence": {
            "h1_rsi14": h1_rsi,
            "h1_atr14": atr,
            "near_support_zone": near_low,
            "near_resistance_zone": near_high,
            "h1_rejection_candle": bullish_rejection if direction == "BUY" else bearish_rejection,
            "m15_ema8": fast,
            "m15_ema21": slow,
            "m15_momentum": "UP" if fast > slow else "DOWN" if fast < slow else "FLAT",
            "confirmation": "WEIGHTED_PARTIAL_EVIDENCE_DEMO",
        },
        "execution_enabled": False,
        "warning": "سیگنال آزمایشی پژوهشی است؛ امتیاز، احتمال برد نیست و هیچ معامله‌ای اجرا نمی‌شود.",
    }


def _trend_candidate(
    symbol: str, horizon: str, bars: list[dict[str, Any]],
    fast_period: int, slow_period: int, confirm_bars: list[dict[str, Any]] | None = None,
    confirm_fast: int = 8, confirm_slow: int = 21,
) -> dict | None:
    """Create a graded, non-executable horizon candidate from partial technical evidence."""
    if len(bars) < max(30, slow_period + 2):
        return None
    closes = [float(row["close"]) for row in bars]
    fast, slow, atr, rsi = _ema(closes, fast_period), _ema(closes, slow_period), _atr(bars), _rsi(closes)
    if fast is None or slow is None or atr is None or atr <= 0 or rsi is None:
        return None
    if fast == slow:
        return None
    direction = "BUY" if fast > slow else "SELL"
    last = bars[-1]
    price = float(last["close"])
    bullish = price > float(last["open"])
    candle_aligned = bullish if direction == "BUY" else not bullish
    price_aligned = price >= slow if direction == "BUY" else price <= slow
    rsi_aligned = (45 <= rsi <= 72) if direction == "BUY" else (28 <= rsi <= 55)
    confirm = "UNAVAILABLE"
    confirm_score = 0
    confirm_bars = confirm_bars or []
    if len(confirm_bars) >= max(30, confirm_slow + 2):
        confirm_close = [float(row["close"]) for row in confirm_bars]
        confirm_fast_value = _ema(confirm_close, confirm_fast)
        confirm_slow_value = _ema(confirm_close, confirm_slow)
        if confirm_fast_value is not None and confirm_slow_value is not None:
            confirm_direction = "BUY" if confirm_fast_value > confirm_slow_value else (
                "SELL" if confirm_fast_value < confirm_slow_value else "FLAT"
            )
            confirm = confirm_direction
            confirm_score = 20 if confirm_direction == direction else 0

    score = 30 + (20 if price_aligned else 0) + (15 if rsi_aligned else 0) + (
        15 if candle_aligned else 0
    ) + confirm_score
    if score < 40:
        return None
    tier = "STRONG" if score >= 80 else "VALID" if score >= 60 else "FORMING"
    tier_index = {"STRONG": 1, "VALID": 2, "FORMING": 3}[tier]
    sign = 1 if direction == "BUY" else -1
    risk = atr
    entry = price
    stop = entry - sign * risk
    zone_step = SYMBOL_PIPS[symbol] * 5
    zone_key = round(entry / zone_step) * zone_step
    source_ts = int(last.get("ts") or 0)
    candidate_id = "demo:" + hashlib.sha256(
        f"{symbol}:{horizon}:{direction}:{zone_key:.8f}:{source_ts}".encode()
    ).hexdigest()[:24]
    return {
        "candidate_id": candidate_id,
        "source_candle_ts": source_ts,
        "label": "DEMO_RESEARCH_CANDIDATE",
        "signal_type": f"{horizon}_TREND_OR_MOMENTUM",
        "horizon": horizon,
        "timeframe": bars[-1].get("timeframe") or horizon,
        "direction": direction,
        "entry": entry,
        "stop_loss": stop,
        "take_profits": [entry + sign * risk * multiple for multiple in (1, 2, 3)],
        "risk_distance": risk,
        "reward_risk": [1, 2, 3],
        "tier": tier,
        "tier_index": tier_index,
        "score": score,
        "evidence": {
            "ema_fast": fast,
            "ema_slow": slow,
            "atr14": atr,
            "rsi14": rsi,
            "price_aligned": price_aligned,
            "rsi_aligned": rsi_aligned,
            "candle_aligned": candle_aligned,
            "higher_timeframe_confirmation": confirm,
        },
        "execution_enabled": False,
        "warning": "سیگنال آزمایشی پژوهشی است؛ امتیاز شواهد احتمال برد نیست و هیچ سفارشی اجرا نمی‌شود.",
    }


def build_workspace_cards(symbol: str, bars: dict[str, list[dict]], context: dict[str, Any] | None = None) -> list[dict]:
    """Build four distinct, auditable observations from validated closed candles.

    These are deliberately not trade signals. They carry no executable entry,
    stop or target until a model passes independent OOS and economic approval.
    """
    symbol = symbol.upper()
    if symbol not in SYMBOL_PIPS:
        raise ValueError("Unsupported Workspace Agent symbol.")
    m5, m15 = bars.get("M5", []), bars.get("M15", [])
    h1, h4, d1 = bars.get("H1", []), bars.get("H4", []), bars.get("D1", [])
    cards = []
    context_facts = _context_facts(context)

    scalp = m5 if len(m5) >= 30 else m15
    c = [x["close"] for x in scalp]
    e8, e21, atr = _ema(c, 8), _ema(c, 21), _atr(scalp)
    rsi = _rsi(c)
    momentum = "UP" if e8 is not None and e21 is not None and e8 > e21 else (
        "DOWN" if e8 is not None and e21 is not None and e8 < e21 else "UNKNOWN")
    scalp_candidate = _trend_candidate(symbol, "SCALP", scalp, 8, 21, h1, 8, 21)
    cards.append(_card(symbol, "SCALP", "DEMO_CANDIDATE_AVAILABLE" if scalp_candidate else ("OBSERVATION_AVAILABLE" if e21 is not None and atr else "INSUFFICIENT_DATA"), {**context_facts,
        "timeframe": "M5" if scalp is m5 else "M15",
        "last_close": c[-1] if c else None, "ema8": e8, "ema21": e21,
        "atr14": atr, "rsi14": rsi, "momentum": momentum,
        "candidate": scalp_candidate,
        "setup": "WEIGHTED_DEMO_CANDIDATE" if scalp_candidate else "WAIT_FOR_VALIDATED_ENTRY",
    }))

    swing = m15 if len(m15) >= 30 else h1
    c = [x["close"] for x in swing]
    e9, e21 = _ema(c, 9), _ema(c, 21)
    swing_trend = "UP" if e9 is not None and e21 is not None and e9 > e21 else (
        "DOWN" if e9 is not None and e21 is not None and e9 < e21 else "UNKNOWN")
    swing_candidate = _trend_candidate(symbol, "SWING", swing, 9, 21, h4, 21, 55)
    cards.append(_card(symbol, "SWING", "DEMO_CANDIDATE_AVAILABLE" if swing_candidate else ("OBSERVATION_AVAILABLE" if e21 is not None else "INSUFFICIENT_DATA"), {**context_facts,
        "timeframe": "M15" if swing is m15 else "H1",
        "last_close": c[-1] if c else None, "ema9": e9, "ema21": e21,
        "trend": swing_trend, "candidate": swing_candidate,
        "setup": "WEIGHTED_DEMO_CANDIDATE" if swing_candidate else "WAIT_FOR_PULLBACK_CONFIRMATION",
    }))

    multi = h4 if len(h4) >= 55 else d1
    c = [x["close"] for x in multi]
    e21, e55 = _ema(c, 21), _ema(c, 55)
    multi_trend = "UP" if e21 is not None and e55 is not None and e21 > e55 else (
        "DOWN" if e21 is not None and e55 is not None and e21 < e55 else "UNKNOWN")
    multi_confirm = d1 if multi is h4 else h4
    multi_candidate = _trend_candidate(symbol, "MULTI_DAY", multi, 21, 55, multi_confirm, 21, 55)
    cards.append(_card(symbol, "MULTI_DAY", "DEMO_CANDIDATE_AVAILABLE" if multi_candidate else ("OBSERVATION_AVAILABLE" if e55 is not None else "INSUFFICIENT_DATA"), {**context_facts,
        "timeframe": "H4" if multi is h4 else "D1",
        "last_close": c[-1] if c else None, "ema21": e21, "ema55": e55,
        "trend": multi_trend, "candidate": multi_candidate,
        "setup": "WEIGHTED_DEMO_CANDIDATE" if multi_candidate else "WAIT_FOR_STRUCTURE_CONFIRMATION",
    }))

    turning = h1 if len(h1) >= 30 else m15
    c = [x["close"] for x in turning]
    rsi_turn = _rsi(c)
    recent = turning[-30:]
    low = min((x["low"] for x in recent), default=None)
    high = max((x["high"] for x in recent), default=None)
    last = c[-1] if c else None
    # Extremes are zones for observation only; no reversal is asserted.
    low_watch = bool(rsi_turn is not None and rsi_turn <= 30 and last is not None and low is not None and last <= low + (last * 0.001))
    high_watch = bool(rsi_turn is not None and rsi_turn >= 70 and last is not None and high is not None and last >= high - (last * 0.001))
    candidate = _turning_candidate(symbol, h1, m15)
    cards.append(_card(symbol, "FUTURE_TURNING_POINT", "RESEARCH_CANDIDATE_AVAILABLE" if candidate else ("OBSERVATION_AVAILABLE" if rsi_turn is not None else "INSUFFICIENT_DATA"), {**context_facts, 
        "timeframe": "H1" if turning is h1 else "M15",
        "last_close": last, "rsi14": rsi_turn,
        "recent_support_zone_low": low, "recent_resistance_zone_high": high,
        "possible_bottom_watch": low_watch, "possible_top_watch": high_watch,
        "candidate": candidate,
        "confirmation": "H1_REJECTION_M15_CONFIRMATION" if candidate else "NOT_CONFIRMED",
        "warning": "A candidate is research-only and unvalidated; it is not an approved trade signal.",
    }))
    return cards
