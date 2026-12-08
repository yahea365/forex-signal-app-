"""Research-only Sweep -> Break -> Trigger pattern.

A sweep is never an entry by itself. This detector requires:
1) a confirmed pivot (right-side confirmation bars already closed),
2) a later breach and reclaim of that pivot,
3) a subsequent close beyond post-sweep internal structure.

Only closed OHLC bars are consumed. No broker/order-flow intent is inferred.
"""
from __future__ import annotations

from math import isfinite
from typing import Any, Sequence


def _rows(bars: Sequence[Any]) -> list[tuple[float, float, float, float]] | None:
    out = []
    for bar in bars:
        try:
            o, h, low, c = map(float, (bar.open, bar.high, bar.low, bar.close))
        except (AttributeError, TypeError, ValueError):
            return None
        if not all(isfinite(x) and x > 0 for x in (o, h, low, c)):
            return None
        if h < max(o, c, low) or low > min(o, c, h):
            return None
        out.append((o, h, low, c))
    return out


def _atr_before(rows: list[tuple[float, float, float, float]],
                end: int, period: int) -> float:
    """ATR over bars ending immediately before index end (end excluded)."""
    if end < period + 1:
        return 0.0
    trs = []
    for i in range(end - period, end):
        o, h, low, c = rows[i]
        prev_close = rows[i - 1][3]
        trs.append(max(h - low, abs(h - prev_close), abs(low - prev_close)))
    return sum(trs) / period


def _pivot_low(rows, index: int, left: int, right: int) -> bool:
    value = rows[index][2]
    return (all(value < rows[j][2] for j in range(index-left, index)) and
            all(value <= rows[j][2] for j in range(index+1, index+right+1)))


def _pivot_high(rows, index: int, left: int, right: int) -> bool:
    value = rows[index][1]
    return (all(value > rows[j][1] for j in range(index-left, index)) and
            all(value >= rows[j][1] for j in range(index+1, index+right+1)))


def sweep_break_trigger(
    bars: Sequence[Any], *, left: int = 3, right: int = 3,
    atr_period: int = 14, min_sweep_atr: float = 0.03,
    max_bars_after_sweep: int = 8, breakout_buffer_atr: float = 0.02,
) -> dict:
    """Detect a completed bullish/bearish S-B-T sequence on the latest close.

    BUY: confirmed pivot low -> later low sweep/reclaim -> later close above
    the highest high formed after the sweep and before the trigger candle.
    SELL is the mirrored construction. A same-bar sweep/trigger is forbidden.
    """
    if left < 1 or right < 1 or atr_period < 2 or max_bars_after_sweep < 1:
        raise ValueError("Invalid pattern parameters")
    if min_sweep_atr < 0 or breakout_buffer_atr < 0:
        raise ValueError("ATR thresholds must be non-negative")
    rows = _rows(bars)
    minimum = max(left + right + atr_period + 4, 25)
    if rows is None or len(rows) < minimum:
        return {"state": "UNKNOWN", "bias": "WAIT",
                "reason": "INSUFFICIENT_OR_INVALID_CLOSED_BARS"}
    n = len(rows)
    trigger = rows[-1]
    candidates = []
    # The latest candle is the trigger; sweep must occur strictly earlier.
    for p in range(left, n - right - 2):
        confirmed_at = p + right
        if confirmed_at >= n - 2:
            continue
        for direction in ("BUY", "SELL"):
            is_pivot = _pivot_low(rows, p, left, right) if direction == "BUY" else _pivot_high(rows, p, left, right)
            if not is_pivot:
                continue
            level = rows[p][2] if direction == "BUY" else rows[p][1]
            for s in range(confirmed_at + 1, n - 1):
                atr = _atr_before(rows, s, atr_period)
                if atr <= 0:
                    continue
                so, sh, sl, sc = rows[s]
                penetration = (level - sl) / atr if direction == "BUY" else (sh - level) / atr
                reclaimed = sl < level and sc > level if direction == "BUY" else sh > level and sc < level
                candle_confirm = sc >= so if direction == "BUY" else sc <= so
                if penetration < min_sweep_atr or not reclaimed or not candle_confirm:
                    continue
                wait = n - 1 - s
                if wait < 1 or wait > max_bars_after_sweep:
                    continue
                structure = max(r[1] for r in rows[s+1:-1]) if direction == "BUY" else min(r[2] for r in rows[s+1:-1])
                buffer = atr * breakout_buffer_atr
                broken = trigger[3] > structure + buffer if direction == "BUY" else trigger[3] < structure - buffer
                trigger_body = trigger[3] > trigger[0] if direction == "BUY" else trigger[3] < trigger[0]
                if broken and trigger_body:
                    candidates.append((s, direction, level, penetration, structure, wait, atr))
    if not candidates:
        return {"state": "NO_CONFIRMED_SEQUENCE", "bias": "WAIT",
                "reason": "SWEEP_RECLAIM_WITHOUT_LATER_STRUCTURE_BREAK"}
    s, direction, level, penetration, structure, wait, atr = max(candidates, key=lambda x: x[0])
    return {
        "state": "BULLISH_SBT_CONFIRMED" if direction == "BUY" else "BEARISH_SBT_CONFIRMED",
        "bias": direction, "pivot_level": level, "sweep_index": s,
        "bars_after_sweep": wait, "penetration_atr": round(penetration, 3),
        "broken_structure": structure, "atr_reference": atr,
        "probability_claim": False,
        "reason": "CONFIRMED_PIVOT_SWEEP_RECLAIM_THEN_LATER_CLOSED_STRUCTURE_BREAK",
    }
