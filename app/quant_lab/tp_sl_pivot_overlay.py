"""Independent, reversible TP/SL re-calculation for ELIA QUANT signals.

This module changes price levels only. It never evaluates signal direction/status,
adds entry filters, or removes a SIGNAL. It uses closed-candle confirmed pivots,
ATR volatility, natural counter-move allowance, and cost-aware reward multiples.
"""
from __future__ import annotations

from typing import Any
import math


def _valid_rows(rows: Any) -> list[dict[str, float]]:
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        try:
            ts = float(row.get("ts", 0))
            o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            if not all(math.isfinite(x) for x in (ts, o, h, l, c)) or l <= 0 or h < l or not l <= min(o, c) <= max(o, c) <= h:
                continue
            out.append({"ts": ts, "open": o, "high": h, "low": l, "close": c})
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda x: x["ts"])


def _atr(rows: list[dict[str, float]], period: int = 14) -> float | None:
    if len(rows) < period + 1:
        return None
    tr = []
    for i in range(1, len(rows)):
        x, prev = rows[i], rows[i - 1]["close"]
        tr.append(max(x["high"] - x["low"], abs(x["high"] - prev), abs(x["low"] - prev)))
    tail = tr[-period:]
    value = sum(tail) / len(tail)
    return value if math.isfinite(value) and value > 0 else None


def _confirmed_pivots(rows: list[dict[str, float]], left: int = 3, right: int = 3):
    highs, lows = [], []
    for i in range(left, len(rows) - right):
        window = rows[i-left:i+right+1]
        h, l = rows[i]["high"], rows[i]["low"]
        if h >= max(x["high"] for j, x in enumerate(window) if j != left):
            highs.append((i, h))
        if l <= min(x["low"] for j, x in enumerate(window) if j != left):
            lows.append((i, l))
    return highs, lows


def calculate_levels(signal: dict[str, Any], candles: Any, *, symbol: str,
                     mode: str, spread_pips: float = 0.0,
                     commission_pips: float = 0.0, slippage_pips: float = 0.0,
                     pip_size: float | None = None) -> dict[str, Any]:
    """Return a level-only overlay; if data is insufficient, preserve original levels."""
    result = dict(signal)
    if signal.get("status") != "SIGNAL":
        return result
    side = str(signal.get("side", "")).upper()
    if side not in ("BUY", "SELL"):
        return result
    pip = pip_size or (0.01 if symbol.upper() == "USDJPY" else 0.0001)
    costs = (spread_pips, commission_pips, slippage_pips)
    if not all(isinstance(x, (int, float)) and math.isfinite(float(x)) and x >= 0 for x in costs) or pip <= 0:
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INVALID_COSTS"}
        return result
    try:
        entry = float(signal["entry"])
        if not math.isfinite(entry) or entry <= 0:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INVALID_ENTRY"}
        return result
    rows = _valid_rows(candles)
    atr = _atr(rows)
    if atr is None or len(rows) < 30:
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INSUFFICIENT_CLOSED_BARS"}
        return result

    highs, lows = _confirmed_pivots(rows)
    # Pivots must be confirmed before the latest candle; no look-ahead pivot use.
    recent = len(rows) - 24
    local_lows = [price for idx, price in lows if idx >= recent and idx < len(rows)-3 and price < entry]
    local_highs = [price for idx, price in highs if idx >= recent and idx < len(rows)-3 and price > entry]
    # The pivot is the invalidation level; ATR buffer accommodates ordinary wick/noise.
    buffer = max(0.25 * atr, 1.5 * pip)
    if side == "BUY":
        pivot = min(local_lows) if local_lows else min(x["low"] for x in rows[-12:])
        sl = pivot - buffer
        risk = entry - sl
    else:
        pivot = max(local_highs) if local_highs else max(x["high"] for x in rows[-12:])
        sl = pivot + buffer
        risk = sl - entry
    if not math.isfinite(risk) or risk <= 0:
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INVALID_PIVOT_RISK"}
        return result

    # Net-cost hurdle is included in target distances, but does not veto an entry.
    cost_price = (float(spread_pips) + float(commission_pips) + float(slippage_pips)) * pip
    direction = 1.0 if side == "BUY" else -1.0
    rr = (1.8, 2.6, 3.4)
    targets = [entry + direction * (risk * ratio + cost_price) for ratio in rr]
    result["stop_loss"] = round(sl, 5 if pip < 0.001 else 3)
    result["take_profits"] = [round(x, 5 if pip < 0.001 else 3) for x in targets]
    result["tp_sl_overlay"] = {
        "status": "APPLIED",
        "version": "pivot-pullback-cost-v1",
        "method": "CONFIRMED_SWING_PIVOT_PLUS_ATR_BUFFER",
        "pivot_price": round(pivot, 5 if pip < 0.001 else 3),
        "atr": round(atr, 6),
        "stop_buffer": round(buffer, 6),
        "risk_distance": round(risk, 6),
        "gross_reward_r_multiples": list(rr),
        "cost_pips_round_trip": round(float(spread_pips) + float(commission_pips) + float(slippage_pips), 4),
        "direction_and_entry_unchanged": True,
        "execution_enabled": False,
        "note": "Level overlay only; must pass historical bid/ask and walk-forward comparison before operational activation."
    }
    return result
