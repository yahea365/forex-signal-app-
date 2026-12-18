"""Post-signal TP/SL sizing using confirmed pivots and ATR.

Only price levels are recalculated. This module never decides whether a signal
exists, changes side/entry/status/identity, or applies entry filters.
"""
from __future__ import annotations

from typing import Any
import math


def _clean_candles(rows: Any) -> list[dict[str, float]]:
    if not isinstance(rows, list):
        return []
    cleaned = []
    for row in rows:
        try:
            ts = float(row.get("ts", 0))
            o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            if not all(math.isfinite(x) for x in (ts, o, h, l, c)):
                continue
            if l <= 0 or h < l or not l <= min(o, c) <= max(o, c) <= h:
                continue
            cleaned.append({"ts": ts, "open": o, "high": h, "low": l, "close": c})
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return sorted(cleaned, key=lambda x: x["ts"])


def _atr(rows: list[dict[str, float]], period: int = 14) -> float | None:
    if len(rows) < period + 1:
        return None
    true_ranges = []
    for i in range(1, len(rows)):
        current, previous_close = rows[i], rows[i - 1]["close"]
        true_ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close),
        ))
    value = sum(true_ranges[-period:]) / period
    return value if math.isfinite(value) and value > 0 else None


def _confirmed_pivots(rows: list[dict[str, float]], left: int = 3, right: int = 3):
    highs, lows = [], []
    for i in range(left, len(rows) - right):
        window = rows[i-left:i+right+1]
        other = window[:left] + window[left+1:]
        if rows[i]["high"] >= max(x["high"] for x in other):
            highs.append((i, rows[i]["high"]))
        if rows[i]["low"] <= min(x["low"] for x in other):
            lows.append((i, rows[i]["low"]))
    return highs, lows


def calculate_levels(
    signal: dict[str, Any],
    candles: Any,
    *,
    symbol: str,
    spread_pips: float = 0.0,
    commission_pips: float = 0.0,
    slippage_pips: float = 0.0,
    pip_size: float | None = None,
) -> dict[str, Any]:
    """Return a copied signal with only SL/TP prices changed when data is valid."""
    result = dict(signal)
    if signal.get("status") not in (None, "SIGNAL"):
        return result

    side = str(signal.get("side") or signal.get("direction") or "").upper()
    if side not in ("BUY", "SELL"):
        return result

    pip = pip_size if pip_size is not None else (0.01 if symbol.upper().endswith("JPY") else 0.0001)
    costs = (spread_pips, commission_pips, slippage_pips)
    if not isinstance(pip, (int, float)) or not math.isfinite(float(pip)) or pip <= 0:
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INVALID_PIP_SIZE"}
        return result
    if not all(isinstance(x, (int, float)) and math.isfinite(float(x)) and x >= 0 for x in costs):
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INVALID_COSTS"}
        return result

    try:
        entry = float(signal["entry"])
        if not math.isfinite(entry) or entry <= 0:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INVALID_ENTRY"}
        return result

    rows = _clean_candles(candles)
    atr = _atr(rows)
    if atr is None or len(rows) < 30:
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INSUFFICIENT_CLOSED_BARS"}
        return result

    highs, lows = _confirmed_pivots(rows)
    # Pivots must be confirmed by three later closed candles.
    recent_from = max(0, len(rows) - 24)
    if side == "BUY":
        candidates = [p for i, p in lows if recent_from <= i < len(rows) - 3 and p < entry]
        pivot = max(candidates) if candidates else min(x["low"] for x in rows[-12:])
    else:
        candidates = [p for i, p in highs if recent_from <= i < len(rows) - 3 and p > entry]
        pivot = min(candidates) if candidates else max(x["high"] for x in rows[-12:])

    buffer = max(0.25 * atr, 1.5 * float(pip))
    pivot_stop = pivot - buffer if side == "BUY" else pivot + buffer
    pivot_risk = entry - pivot_stop if side == "BUY" else pivot_stop - entry
    if not math.isfinite(pivot_risk) or pivot_risk <= 0:
        result["tp_sl_overlay"] = {"status": "UNCHANGED_INVALID_PIVOT_RISK"}
        return result

    # Strictly widen-or-preserve: never move an existing stop closer to entry
    # or shorten an existing target distance.
    try:
        old_stop = float(signal.get("stop_loss"))
        old_stop_distance = (entry - old_stop) if side == "BUY" else (old_stop - entry)
        if not math.isfinite(old_stop_distance) or old_stop_distance < 0:
            old_stop_distance = 0.0
    except (TypeError, ValueError):
        old_stop_distance = 0.0
    risk = max(pivot_risk, old_stop_distance)
    stop = entry - risk if side == "BUY" else entry + risk

    old_targets = []
    raw_targets = signal.get("take_profits")
    if isinstance(raw_targets, list):
        for value in raw_targets:
            try:
                distance = (entry - float(value)) if side == "SELL" else (float(value) - entry)
                if math.isfinite(distance) and distance > 0:
                    old_targets.append(distance)
            except (TypeError, ValueError):
                continue
    cost_price = sum(float(x) for x in costs) * float(pip)
    direction = 1.0 if side == "BUY" else -1.0
    ratios = (1.8, 2.6, 3.4)
    calculated = [risk * ratio + cost_price for ratio in ratios]
    target_distances = [
        max(calculated[i], old_targets[i] if i < len(old_targets) else 0.0)
        for i in range(3)
    ]
    targets = [entry + direction * distance for distance in target_distances]
    digits = 3 if float(pip) >= 0.001 else 5
    scale = 10 ** digits
    # Round away from entry so tick normalization can never tighten an exit.
    if side == "BUY":
        rounded_stop = math.floor(stop * scale + 1e-10) / scale
        rounded_targets = [math.ceil(x * scale - 1e-10) / scale for x in targets]
    else:
        rounded_stop = math.ceil(stop * scale - 1e-10) / scale
        rounded_targets = [math.floor(x * scale + 1e-10) / scale for x in targets]
    result["stop_loss"] = rounded_stop
    result["take_profits"] = rounded_targets
    result["tp_sl_overlay"] = {
        "status": "APPLIED",
        "version": "confirmed-pivot-atr-cost-v1",
        "method": "CONFIRMED_SWING_PIVOT_PLUS_ATR_BUFFER",
        "pivot_price": round(pivot, digits),
        "atr14": round(atr, 6),
        "stop_buffer": round(buffer, 6),
        "risk_distance": round(risk, 6),
        "pivot_risk_distance": round(pivot_risk, 6),
        "widen_only": True,
        "reward_r_multiples": list(ratios),
        "round_trip_cost_pips": round(sum(float(x) for x in costs), 4),
        "direction_entry_and_signal_identity_unchanged": True,
        "execution_enabled": False,
    }
    return result
