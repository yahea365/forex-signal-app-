"""Research-only V2 features: separate move-activity timing from direction."""
from __future__ import annotations
from math import isfinite
from statistics import median
from typing import Any, Sequence


def _valid(bars: Sequence[Any], minimum: int) -> bool:
    if len(bars) < minimum:
        return False
    for b in bars:
        vals = (b.open, b.high, b.low, b.close)
        if not all(isfinite(float(v)) and float(v) > 0 for v in vals):
            return False
        if b.high < max(b.open, b.close, b.low) or b.low > min(b.open, b.close, b.high):
            return False
    return True


def _atr_at(bars: Sequence[Any], end: int, period: int) -> float:
    if end < period + 1:
        return 0.0
    rows = bars[:end]
    trs = [max(cur.high-cur.low, abs(cur.high-prev.close), abs(cur.low-prev.close))
           for prev, cur in zip(rows, rows[1:])]
    sample = trs[-period:]
    return sum(sample) / period if len(sample) == period else 0.0


def move_activity_forecast(bars: Sequence[Any], period: int = 14,
                           baseline_windows: int = 60,
                           spread_price: float | None = None,
                           max_spread_to_atr: float = 0.12) -> dict:
    """Describe volatility activity versus past ATR windows, not future direction."""
    if period < 2 or baseline_windows < 10 or max_spread_to_atr <= 0:
        raise ValueError("Invalid activity parameters")
    minimum = period + baseline_windows + 2
    if not _valid(bars, minimum):
        return {"state": "UNKNOWN", "activity_score": 0.0,
                "reason": "INSUFFICIENT_OR_INVALID_CLOSED_BARS"}
    current_atr = _atr_at(bars, len(bars), period)
    historical = [_atr_at(bars, end, period)
                  for end in range(len(bars)-baseline_windows-1, len(bars)-1)]
    historical = [x for x in historical if x > 0 and isfinite(x)]
    if current_atr <= 0 or len(historical) < baseline_windows // 2:
        return {"state": "UNKNOWN", "activity_score": 0.0,
                "reason": "ATR_BASELINE_UNAVAILABLE"}
    base = median(historical)
    ratio = current_atr / base if base > 0 else 1.0
    percentile = sum(x <= current_atr for x in historical) / len(historical)
    score = min(1.0, max(0.0, 0.5*min(ratio/2.5, 1.0) + 0.5*percentile))
    state = "EXPANSION" if ratio >= 1.5 and percentile >= 0.75 else (
        "QUIET" if ratio <= 0.70 and percentile <= 0.30 else "NORMAL")
    spread_ratio = None
    cost_gate = "NOT_PROVIDED"
    if spread_price is not None:
        if not isfinite(float(spread_price)) or spread_price < 0:
            return {"state": "UNKNOWN", "activity_score": 0.0,
                    "reason": "INVALID_SPREAD"}
        spread_ratio = float(spread_price) / current_atr
        cost_gate = "HIGH_COST" if spread_ratio > max_spread_to_atr else "COST_OK"
    return {"state": state, "activity_score": round(score, 3),
            "atr": current_atr, "baseline_median_atr": base,
            "atr_ratio": round(ratio, 3),
            "historical_percentile": round(percentile, 3),
            "spread_to_atr": round(spread_ratio, 4) if spread_ratio is not None else None,
            "cost_gate": cost_gate,
            "reason": "VOLATILITY_ACTIVITY_ONLY_DIRECTION_NOT_PREDICTED"}


def direction_activity_separation(bars: Sequence[Any],
                                  spread_price: float | None = None) -> dict:
    """Return separate direction and activity views; never blend them."""
    from app.forecast_features_v1 import horizon_bias
    return {
        "direction": horizon_bias(bars),
        "move_activity": move_activity_forecast(bars, spread_price=spread_price),
        "interpretation": "High activity with mixed direction means volatility may rise without a reliable BUY/SELL edge.",
        "probability_claim": False,
    }
