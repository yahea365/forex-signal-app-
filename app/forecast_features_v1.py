"""Research-only forecasting features for Elia Trade V3.

These features are deliberately NOT wired into live signal decisions yet.
Outputs are deterministic research scores, not calibrated probabilities.
All calculations use closed bars and exclude the current bar from reference levels.
"""
from __future__ import annotations

from math import isfinite
from typing import Any, Sequence


def _valid(bars: Sequence[Any], minimum: int = 25) -> bool:
    if len(bars) < minimum:
        return False
    for b in bars:
        values = (b.open, b.high, b.low, b.close)
        if not all(isfinite(float(x)) and float(x) > 0 for x in values):
            return False
        if b.high < max(b.open, b.close, b.low) or b.low > min(b.open, b.close, b.high):
            return False
    return True


def _atr(bars: Sequence[Any], period: int = 14) -> float:
    if len(bars) < period + 1:
        return 0.0
    trs = []
    for prev, cur in zip(bars[-period-1:-1], bars[-period:]):
        trs.append(max(cur.high-cur.low, abs(cur.high-prev.close), abs(cur.low-prev.close)))
    return sum(trs) / len(trs)


def liquidity_sweep(bars: Sequence[Any], lookback: int = 20,
                    atr_period: int = 14, min_penetration_atr: float = 0.03) -> dict:
    """Detect a confirmed stop-run/reclaim on the latest CLOSED candle.

    BUY setup: price trades below the previous N-bar low and closes back above it.
    SELL setup: price trades above the previous N-bar high and closes back below it.
    The swept level is computed without the signal candle (no look-ahead).
    """
    if lookback < 5 or atr_period < 2 or not 0 <= min_penetration_atr <= 1:
        raise ValueError("Invalid sweep parameters")
    if len(bars) < max(lookback + 1, atr_period + 1) or not _valid(bars, max(lookback + 1, 25)):
        return {"state": "UNKNOWN", "bias": "WAIT", "score": 0.0,
                "reason": "INSUFFICIENT_OR_INVALID_CLOSED_BARS"}

    ref = bars[-lookback-1:-1]
    bar = bars[-1]
    atr = _atr(bars[:-1], atr_period)
    if atr <= 0:
        return {"state": "UNKNOWN", "bias": "WAIT", "score": 0.0, "reason": "ATR_UNAVAILABLE"}

    prior_low = min(x.low for x in ref)
    prior_high = max(x.high for x in ref)
    lower_pen = (prior_low - bar.low) / atr
    upper_pen = (bar.high - prior_high) / atr
    body = abs(bar.close - bar.open)
    lower_wick = min(bar.open, bar.close) - bar.low
    upper_wick = bar.high - max(bar.open, bar.close)
    candle_range = max(bar.high - bar.low, 1e-12)

    sellside_reclaim = (bar.low < prior_low and bar.close > prior_low
                        and lower_pen >= min_penetration_atr
                        and bar.close >= bar.open)
    buyside_reclaim = (bar.high > prior_high and bar.close < prior_high
                       and upper_pen >= min_penetration_atr
                       and bar.close <= bar.open)

    if sellside_reclaim and not buyside_reclaim:
        wick_ratio = lower_wick / candle_range
        close_location = (bar.close - bar.low) / candle_range
        score = min(1.0, 0.45 + 0.30 * min(lower_pen / 0.5, 1.0)
                    + 0.25 * min(wick_ratio / 0.6, 1.0))
        return {"state": "SELL_SIDE_SWEEP_RECLAIM", "bias": "BUY",
                "score": round(score, 3), "level": prior_low,
                "penetration_atr": round(lower_pen, 3),
                "wick_ratio": round(wick_ratio, 3),
                "close_location": round(close_location, 3),
                "reason": "LOW_BREACHED_THEN_RECLAIMED_ON_CLOSED_BAR"}

    if buyside_reclaim and not sellside_reclaim:
        wick_ratio = upper_wick / candle_range
        close_location = (bar.high - bar.close) / candle_range
        score = min(1.0, 0.45 + 0.30 * min(upper_pen / 0.5, 1.0)
                    + 0.25 * min(wick_ratio / 0.6, 1.0))
        return {"state": "BUY_SIDE_SWEEP_RECLAIM", "bias": "SELL",
                "score": round(score, 3), "level": prior_high,
                "penetration_atr": round(upper_pen, 3),
                "wick_ratio": round(wick_ratio, 3),
                "close_location": round(close_location, 3),
                "reason": "HIGH_BREACHED_THEN_REJECTED_ON_CLOSED_BAR"}

    return {"state": "NO_CONFIRMED_SWEEP", "bias": "WAIT", "score": 0.0,
            "prior_low": prior_low, "prior_high": prior_high,
            "reason": "NO_CLOSED_BAR_RECLAIM"}


def directional_change(bars: Sequence[Any], threshold_atr: float = 1.0,
                       atr_period: int = 14) -> dict:
    """Simple directional-change state machine using an ATR-scaled reversal threshold.

    It reports the latest confirmed direction and distance from the running extreme.
    It is a structural event feature, not a standalone entry signal.
    """
    if threshold_atr <= 0 or atr_period < 2:
        raise ValueError("Invalid directional-change parameters")
    if not _valid(bars, max(atr_period + 1, 25)):
        return {"state": "UNKNOWN", "direction": 0, "confirmed": False}
    scale = _atr(bars[:-1], atr_period)
    if scale <= 0:
        return {"state": "UNKNOWN", "direction": 0, "confirmed": False}
    threshold = scale * threshold_atr
    closes = [float(b.close) for b in bars]
    direction = 0
    extreme = closes[0]
    extreme_index = 0
    event_index = None
    for i, price in enumerate(closes[1:], 1):
        if direction == 0:
            if price >= extreme + threshold:
                direction = 1
                event_index = i
                extreme, extreme_index = price, i
            elif price <= extreme - threshold:
                direction = -1
                event_index = i
                extreme, extreme_index = price, i
            elif price > extreme:
                extreme, extreme_index = price, i
            elif price < extreme:
                extreme, extreme_index = price, i
        elif direction > 0:
            if price > extreme:
                extreme, extreme_index = price, i
            elif extreme - price >= threshold:
                direction = -1
                event_index = i
                extreme, extreme_index = price, i
        else:
            if price < extreme:
                extreme, extreme_index = price, i
            elif price - extreme >= threshold:
                direction = 1
                event_index = i
                extreme, extreme_index = price, i
    return {"state": "UP_CONFIRMED" if direction > 0 else
            "DOWN_CONFIRMED" if direction < 0 else "UNCONFIRMED",
            "direction": direction, "confirmed": direction != 0,
            "threshold": threshold, "last_event_index": event_index,
            "extreme": extreme, "extreme_index": extreme_index}


def horizon_bias(bars: Sequence[Any], lookback: int = 20) -> dict:
    """A transparent, non-probabilistic directional feature for one timeframe."""
    if lookback < 5 or not _valid(bars, lookback + 1):
        return {"direction": 0, "label": "UNKNOWN", "strength": 0.0}
    closes = [float(b.close) for b in bars[-lookback-1:]]
    net = closes[-1] - closes[0]
    path = sum(abs(closes[i] - closes[i-1]) for i in range(1, len(closes)))
    efficiency = abs(net) / path if path else 0.0
    # Compare recent and preceding half-window drift to avoid relying on one endpoint.
    mid = len(closes) // 2
    first = closes[mid] - closes[0]
    second = closes[-1] - closes[mid]
    same_sign = first != 0 and second != 0 and (first > 0) == (second > 0)
    direction = 1 if net > 0 else -1 if net < 0 else 0
    strength = min(1.0, efficiency) * (1.0 if same_sign else 0.5)
    if strength < 0.12:
        direction = 0
    return {"direction": direction,
            "label": "UP" if direction > 0 else "DOWN" if direction < 0 else "MIXED",
            "strength": round(strength, 3), "efficiency": round(efficiency, 3),
            "halves_aligned": same_sign}


def ensemble_forecast(h1: Sequence[Any], h4: Sequence[Any], d1: Sequence[Any]) -> dict:
    """Weighted H1/H4/D1 consensus. No probability is emitted.

    D1 and H4 carry more weight than H1 for the 2-5 day context.
    Missing/weak inputs reduce coverage; disagreement yields MIXED/WAIT.
    """
    parts = {"H1": horizon_bias(h1), "H4": horizon_bias(h4), "D1": horizon_bias(d1)}
    weights = {"H1": 1.0, "H4": 2.0, "D1": 3.0}
    available = [k for k, v in parts.items() if v["direction"] != 0]
    coverage = sum(weights[k] for k in available) / sum(weights.values())
    if not available:
        return {"label": "UNKNOWN", "bias": 0, "strength": 0.0,
                "coverage": 0.0, "horizons": parts,
                "note": "Insufficient directional agreement; no forecast."}
    vote = sum(weights[k] * parts[k]["direction"] * parts[k]["strength"] for k in available)
    norm = sum(weights[k] * parts[k]["strength"] for k in available)
    consensus = vote / norm if norm else 0.0
    if coverage < 0.5 or abs(consensus) < 0.35:
        label, bias = "MIXED", 0
    else:
        label, bias = ("UP", 1) if consensus > 0 else ("DOWN", -1)
    return {"label": label, "bias": bias, "strength": round(abs(consensus), 3),
            "coverage": round(coverage, 3), "horizons": parts,
            "note": "Heuristic directional consensus only; not a calibrated probability or trade instruction."}
