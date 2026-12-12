"""Research-only regime-aware path assessment for Elia Trade.

No orders, no calibrated probabilities, and no live-engine integration.
Uses closed OHLC bars only. Scores are descriptive diagnostics.
"""
from __future__ import annotations

from math import isfinite
from statistics import median
from typing import Any, Sequence


def _valid(bars: Sequence[Any], minimum: int) -> bool:
    if len(bars) < minimum:
        return False
    for bar in bars:
        try:
            o, h, low, c = (float(bar.open), float(bar.high),
                            float(bar.low), float(bar.close))
        except (AttributeError, TypeError, ValueError):
            return False
        if not all(isfinite(x) and x > 0 for x in (o, h, low, c)):
            return False
        if h < max(o, c, low) or low > min(o, c, h):
            return False
    return True


def _atr_values(bars: Sequence[Any], period: int) -> list[float]:
    out = []
    for i in range(1, len(bars)):
        cur, prev = bars[i], bars[i - 1]
        out.append(max(float(cur.high) - float(cur.low),
                       abs(float(cur.high) - float(prev.close)),
                       abs(float(cur.low) - float(prev.close))))
    return [sum(out[i-period:i]) / period
            for i in range(period, len(out) + 1)]


def _efficiency(closes: list[float]) -> float:
    path = sum(abs(b - a) for a, b in zip(closes, closes[1:]))
    return abs(closes[-1] - closes[0]) / path if path > 0 else 0.0


def assess_market_path(bars: Sequence[Any], spread_price: float | None = None,
                       atr_period: int = 14, windows: tuple[int, ...] = (12, 24, 48),
                       max_spread_to_atr: float = 0.12) -> dict:
    """Classify regime and estimate directional agreement across lookbacks.

    TRENDING requires aligned multi-window direction and directional efficiency.
    RANGE/TRANSITION/UNKNOWN deliberately return WAIT unless evidence is clear.
    VOLATILITY_EXPANSION is an activity state, not a directional forecast.
    """
    if atr_period < 2 or not windows or any(w < 5 for w in windows):
        raise ValueError("Invalid periods/windows")
    if len(set(windows)) != len(windows) or max_spread_to_atr <= 0:
        raise ValueError("Windows must be unique and cost threshold positive")
    minimum = max(windows) + atr_period + 2
    if not _valid(bars, minimum):
        return {"regime": "UNKNOWN", "bias": "WAIT", "score": 0.0,
                "cost_gate": "UNKNOWN", "reason": "INSUFFICIENT_OR_INVALID_BARS"}

    closes = [float(b.close) for b in bars]
    current_atrs = _atr_values(bars, atr_period)
    if len(current_atrs) < 20:
        return {"regime": "UNKNOWN", "bias": "WAIT", "score": 0.0,
                "cost_gate": "UNKNOWN", "reason": "ATR_HISTORY_UNAVAILABLE"}
    current_atr = current_atrs[-1]
    baseline = median(current_atrs[-min(60, len(current_atrs)):-1])
    if current_atr <= 0 or baseline <= 0:
        return {"regime": "UNKNOWN", "bias": "WAIT", "score": 0.0,
                "cost_gate": "UNKNOWN", "reason": "ATR_INVALID"}
    vol_ratio = current_atr / baseline
    activity = ("VOLATILITY_EXPANSION" if vol_ratio >= 1.5 else
                "LOW_VOLATILITY" if vol_ratio <= 0.7 else "NORMAL_VOLATILITY")

    parts = {}
    votes = []
    for window in windows:
        segment = closes[-window-1:]
        net = segment[-1] - segment[0]
        efficiency = _efficiency(segment)
        direction = 1 if net > 0 else -1 if net < 0 else 0
        # Ignore near-flat paths; do not convert tiny drift into a trend.
        if efficiency < 0.18:
            direction = 0
        parts[str(window)] = {"direction": direction,
                              "efficiency": round(efficiency, 3)}
        votes.append(direction)

    nonzero = [v for v in votes if v]
    aligned = bool(nonzero) and len(nonzero) == len(votes) and len(set(nonzero)) == 1
    agreement = len(nonzero) / len(votes)
    avg_eff = sum(parts[str(w)]["efficiency"] for w in windows) / len(windows)
    if aligned and avg_eff >= 0.28:
        regime = "TRENDING_UP" if nonzero[0] > 0 else "TRENDING_DOWN"
        bias = "BUY" if nonzero[0] > 0 else "SELL"
    elif agreement == 0:
        regime, bias = "RANGE_OR_CHOP", "WAIT"
    else:
        regime, bias = "TRANSITION_OR_MIXED", "WAIT"

    spread_ratio = None
    cost_gate = "NOT_PROVIDED"
    if spread_price is not None:
        try:
            spread = float(spread_price)
        except (TypeError, ValueError):
            spread = float("nan")
        if not isfinite(spread) or spread < 0:
            return {"regime": "UNKNOWN", "bias": "WAIT", "score": 0.0,
                    "cost_gate": "INVALID", "reason": "INVALID_SPREAD"}
        spread_ratio = spread / current_atr
        cost_gate = "HIGH_COST" if spread_ratio > max_spread_to_atr else "COST_OK"
        if cost_gate == "HIGH_COST":
            bias = "WAIT"

    score = min(1.0, avg_eff * agreement) if aligned else 0.0
    return {
        "regime": regime, "activity": activity, "bias": bias,
        "score": round(score, 3), "agreement": round(agreement, 3),
        "average_efficiency": round(avg_eff, 3),
        "atr_ratio": round(vol_ratio, 3),
        "spread_to_atr": round(spread_ratio, 4) if spread_ratio is not None else None,
        "cost_gate": cost_gate, "windows": parts,
        "probability_claim": False,
        "reason": "MULTIWINDOW_REGIME_DIAGNOSTIC_NOT_A_STANDALONE_ENTRY",
    }
