"""Pre-move watch engine (research-only) for Elia Trade.

Detects conditions that historically may precede expansion; it does not claim
to know future direction. Uses closed bars only and emits WATCH/WAIT plus a
separate directional tilt. Not connected to production signal execution.
"""
from __future__ import annotations

from math import isfinite
from statistics import median
from typing import Any, Sequence


def _read(bars: Sequence[Any]) -> list[tuple[float, float, float, float]]:
    rows = []
    for b in bars:
        try:
            o, h, low, c = map(float, (b.open, b.high, b.low, b.close))
        except (AttributeError, TypeError, ValueError):
            return []
        if not all(isfinite(x) and x > 0 for x in (o, h, low, c)):
            return []
        if h < max(o, c, low) or low > min(o, c, h):
            return []
        rows.append((o, h, low, c))
    return rows


def _true_ranges(rows: list[tuple[float, float, float, float]]) -> list[float]:
    out = []
    for i, (_, h, low, _) in enumerate(rows):
        prev_close = rows[i-1][3] if i else rows[i][0]
        out.append(max(h-low, abs(h-prev_close), abs(low-prev_close)))
    return out


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def pre_move_watch(bars: Sequence[Any], atr_period: int = 14,
                   compression_window: int = 8, baseline_window: int = 40,
                   spread_price: float | None = None,
                   max_spread_to_atr: float = 0.12) -> dict:
    """Return expansion readiness and a separate, deliberately cautious tilt.

    WATCH requires at least two independent precursors among compression,
    volatility acceleration and range/ATR expansion. Direction is not inferred
    from volatility; it is assessed separately from recent signed returns and
    candle close-location pressure. Scores are heuristic, not probabilities.
    """
    if atr_period < 3 or compression_window < 4 or baseline_window < 20:
        raise ValueError("Invalid windows")
    if max_spread_to_atr <= 0:
        raise ValueError("Invalid spread threshold")
    minimum = atr_period + baseline_window + compression_window + 2
    rows = _read(bars)
    if len(rows) < minimum:
        return {"state": "UNKNOWN", "tilt": "NEUTRAL", "reason": "INSUFFICIENT_OR_INVALID_CLOSED_BARS",
                "probability_claim": False}
    trs = _true_ranges(rows)
    atrs = [_mean(trs[i-atr_period+1:i+1]) for i in range(atr_period-1, len(trs))]
    if len(atrs) < baseline_window + compression_window + 1:
        return {"state": "UNKNOWN", "tilt": "NEUTRAL", "reason": "ATR_HISTORY_UNAVAILABLE",
                "probability_claim": False}
    current_atr = atrs[-1]
    prior_atrs = atrs[-baseline_window-1:-1]
    baseline_atr = median(prior_atrs)
    if current_atr <= 0 or baseline_atr <= 0:
        return {"state": "UNKNOWN", "tilt": "NEUTRAL", "reason": "ATR_INVALID",
                "probability_claim": False}

    # Compression compares the latest closed-bar range with the preceding baseline.
    ranges = [r[1]-r[2] for r in rows]
    recent_range = _mean(ranges[-compression_window:])
    baseline_ranges = ranges[-baseline_window-compression_window:-compression_window]
    baseline_range = median(baseline_ranges)
    compression_ratio = recent_range / baseline_range if baseline_range > 0 else 1.0

    # Volatility acceleration is a trailing comparison, not a future estimate.
    short_vol = _mean(atrs[-5:])
    long_vol = median(atrs[-baseline_window-5:-5])
    acceleration = short_vol / long_vol if long_vol > 0 else 1.0
    range_atr = (ranges[-1] / current_atr) if current_atr else 0.0
    contraction = compression_ratio <= 0.78
    accelerating = acceleration >= 1.18
    range_expansion = range_atr >= 1.35
    precursors = sum((contraction, accelerating, range_expansion))
    state = "WATCH" if precursors >= 2 else "QUIET" if contraction else "NORMAL"

    # Directional tilt uses signed close changes and close location; activity does not vote.
    close_changes = [rows[i][3] - rows[i-1][3] for i in range(len(rows)-5, len(rows))]
    signed_drift = _mean(close_changes) / current_atr if current_atr else 0.0
    candle_pressure = _mean([
        ((c-low) / (h-low) * 2.0 - 1.0) if h > low else 0.0
        for _, h, low, c in rows[-5:]
    ])
    if signed_drift > 0.08 and candle_pressure > 0.12:
        tilt = "UP"
    elif signed_drift < -0.08 and candle_pressure < -0.12:
        tilt = "DOWN"
    else:
        tilt = "NEUTRAL"

    spread_ratio = None
    cost_gate = "NOT_PROVIDED"
    if spread_price is not None:
        try:
            spread = float(spread_price)
        except (TypeError, ValueError):
            spread = float("nan")
        if not isfinite(spread) or spread < 0:
            return {"state": "UNKNOWN", "tilt": "NEUTRAL", "reason": "INVALID_SPREAD",
                    "probability_claim": False}
        spread_ratio = spread / current_atr
        cost_gate = "HIGH_COST" if spread_ratio > max_spread_to_atr else "COST_OK"
        if cost_gate == "HIGH_COST":
            state, tilt = "WAIT_COST", "NEUTRAL"

    score = precursors / 3.0
    return {
        "state": state, "tilt": tilt, "precursor_count": precursors,
        "readiness_score": round(score, 3), "compression_ratio": round(compression_ratio, 3),
        "volatility_acceleration": round(acceleration, 3), "last_range_to_atr": round(range_atr, 3),
        "atr": current_atr, "spread_to_atr": round(spread_ratio, 4) if spread_ratio is not None else None,
        "cost_gate": cost_gate, "probability_claim": False,
        "reason": "PRE_MOVE_CONDITION_WATCH_NOT_DIRECTION_OR_ENTRY_SIGNAL",
    }
