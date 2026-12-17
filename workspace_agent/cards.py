"""Four independent Workspace Agent research cards; never emit trade orders."""
from __future__ import annotations

from statistics import mean
from typing import Any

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


def build_workspace_cards(symbol: str, bars: dict[str, list[dict]]) -> list[dict]:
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

    scalp = m5 if len(m5) >= 30 else m15
    c = [x["close"] for x in scalp]
    e8, e21, atr = _ema(c, 8), _ema(c, 21), _atr(scalp)
    rsi = _rsi(c)
    momentum = "UP" if e8 is not None and e21 is not None and e8 > e21 else (
        "DOWN" if e8 is not None and e21 is not None and e8 < e21 else "UNKNOWN")
    cards.append(_card(symbol, "SCALP", "OBSERVATION_AVAILABLE" if e21 is not None and atr else "INSUFFICIENT_DATA", {
        "timeframe": "M5" if scalp is m5 else "M15",
        "last_close": c[-1] if c else None, "ema8": e8, "ema21": e21,
        "atr14": atr, "rsi14": rsi, "momentum": momentum,
        "setup": "WAIT_FOR_VALIDATED_ENTRY",
    }))

    swing = m15 if len(m15) >= 30 else h1
    c = [x["close"] for x in swing]
    e9, e21 = _ema(c, 9), _ema(c, 21)
    swing_trend = "UP" if e9 is not None and e21 is not None and e9 > e21 else (
        "DOWN" if e9 is not None and e21 is not None and e9 < e21 else "UNKNOWN")
    cards.append(_card(symbol, "SWING", "OBSERVATION_AVAILABLE" if e21 is not None else "INSUFFICIENT_DATA", {
        "timeframe": "M15" if swing is m15 else "H1",
        "last_close": c[-1] if c else None, "ema9": e9, "ema21": e21,
        "trend": swing_trend, "setup": "WAIT_FOR_PULLBACK_CONFIRMATION",
    }))

    multi = h4 if len(h4) >= 55 else d1
    c = [x["close"] for x in multi]
    e21, e55 = _ema(c, 21), _ema(c, 55)
    multi_trend = "UP" if e21 is not None and e55 is not None and e21 > e55 else (
        "DOWN" if e21 is not None and e55 is not None and e21 < e55 else "UNKNOWN")
    cards.append(_card(symbol, "MULTI_DAY", "OBSERVATION_AVAILABLE" if e55 is not None else "INSUFFICIENT_DATA", {
        "timeframe": "H4" if multi is h4 else "D1",
        "last_close": c[-1] if c else None, "ema21": e21, "ema55": e55,
        "trend": multi_trend, "setup": "WAIT_FOR_STRUCTURE_CONFIRMATION",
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
    cards.append(_card(symbol, "FUTURE_TURNING_POINT", "OBSERVATION_AVAILABLE" if rsi_turn is not None else "INSUFFICIENT_DATA", {
        "timeframe": "H1" if turning is h1 else "M15",
        "last_close": last, "rsi14": rsi_turn,
        "recent_support_zone_low": low, "recent_resistance_zone_high": high,
        "possible_bottom_watch": low_watch, "possible_top_watch": high_watch,
        "confirmation": "NOT_CONFIRMED",
        "warning": "Extrema are historical observation zones, not predictive or executable levels.",
    }))
    return cards
