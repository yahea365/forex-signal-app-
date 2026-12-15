"""ATR-adaptive H4 medium-wave segmentation for YK65."""
from __future__ import annotations
import math
from statistics import median
from typing import Any

def identify_atr_adaptive_swings(bars: list[dict[str, Any]], *, pip_size: float = 0.0001,
                                 atr_period: int = 14, reversal_atr: float = 1.25,
                                 timeframe: str = "H4", frame_ms: int = 14_400_000,
                                 wave_class: str = "MEDIUM_WAVE") -> dict[str, Any]:
    """Causal descriptive swing detector; confirms a pivot only after threshold reversal."""
    if not isinstance(bars, list) or len(bars) < max(atr_period + 2, 20):
        return {"state": "WAIT", "reason": "INSUFFICIENT_H4_HISTORY", "waves": []}
    if not (math.isfinite(pip_size) and pip_size > 0 and math.isfinite(reversal_atr) and reversal_atr > 0):
        raise ValueError("INVALID_WAVE_PARAMETERS")
    clean = []
    previous_ts = -1
    for bar in bars:
        if not isinstance(bar, dict):
            raise ValueError("INVALID_H4_BAR")
        ts = bar.get("ts")
        values = [bar.get(k) for k in ("open", "high", "low", "close")]
        if not isinstance(ts, int) or isinstance(ts, bool) or ts <= previous_ts:
            raise ValueError("INVALID_H4_TIMESTAMP")
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0 for v in values):
            raise ValueError("INVALID_H4_PRICE")
        op, hi, lo, cl = map(float, values)
        if lo > min(op, cl) or hi < max(op, cl) or lo > hi:
            raise ValueError("INVALID_H4_OHLC_GEOMETRY")
        clean.append({"ts": ts, "open": op, "high": hi, "low": lo, "close": cl})
        previous_ts = ts
    ranges = []
    for i, bar in enumerate(clean):
        prev = clean[i - 1]["close"] if i else bar["close"]
        ranges.append(max(bar["high"] - bar["low"], abs(bar["high"] - prev), abs(bar["low"] - prev)))
    atr = sum(ranges[-atr_period:]) / atr_period
    median_range = median(ranges[-min(2 * atr_period, len(ranges)):])
    threshold = max(reversal_atr * atr, 0.75 * median_range)
    if not math.isfinite(threshold) or threshold <= 0:
        return {"state": "WAIT", "reason": "INVALID_VOLATILITY_SCALE", "waves": []}
    direction = 0
    origin = 0
    extreme_index = 0
    extreme = clean[0]["close"]
    waves = []
    for i in range(1, len(clean)):
        bar = clean[i]
        if direction == 0:
            move = bar["close"] - clean[origin]["close"]
            if abs(move) >= threshold:
                direction = 1 if move > 0 else -1
                extreme_index = i
                extreme = bar["high"] if direction > 0 else bar["low"]
            continue
        if direction > 0:
            if bar["high"] >= extreme:
                extreme, extreme_index = bar["high"], i
            if extreme - bar["close"] >= threshold:
                waves.append(_make_wave(len(waves) + 1, "UP", clean[origin], clean[extreme_index], extreme, pip_size, threshold, frame_ms))
                origin, direction, extreme_index, extreme = extreme_index, -1, i, bar["low"]
        else:
            if bar["low"] <= extreme:
                extreme, extreme_index = bar["low"], i
            if bar["close"] - extreme >= threshold:
                waves.append(_make_wave(len(waves) + 1, "DOWN", clean[origin], clean[extreme_index], extreme, pip_size, threshold, frame_ms))
                origin, direction, extreme_index, extreme = extreme_index, 1, i, bar["high"]
    if direction:
        last = clean[-1]
        waves.append({
            "wave_id": "W" + str(len(waves) + 1),
            "direction": "UP" if direction > 0 else "DOWN",
            "status": "UNCONFIRMED_CURRENT_LEG",
            "start_time_ms": clean[origin]["ts"], "end_time_ms": last["ts"],
            "start_price": clean[origin]["close"], "current_extreme_price": extreme,
            "current_close": last["close"],
            "move_pips": abs(extreme - clean[origin]["close"]) / pip_size,
            "duration_bars": len(clean) - 1 - origin,
            "reversal_threshold_price": threshold,
        })
    return {
        "state": "READY", "timeframe": timeframe, "wave_class": wave_class,
        "atr14_price": atr, "adaptive_reversal_threshold_price": threshold,
        "adaptive_reversal_threshold_pips": threshold / pip_size,
        "reversal_atr_multiplier": reversal_atr, "median_recent_true_range_price": median_range,
        "confirmed_wave_count": sum(w["status"] == "CONFIRMED_BY_LATER_REVERSAL" for w in waves),
        "waves": waves, "method_status": "CAUSAL_DESCRIPTIVE_HEURISTIC_NOT_VALIDATED",
        "pivot_status": "CONFIRMED_ONLY_AFTER_THRESHOLD_REVERSAL",
        "fixed_pip_wave_size": False, "probability": None, "execution_enabled": False,
    }

def _make_wave(index: int, direction: str, start: dict, end: dict, extreme: float,
               pip_size: float, threshold: float, frame_ms: int) -> dict:
    signed = (float(extreme) - float(start["close"])) / pip_size
    return {
        "wave_id": "W" + str(index), "direction": direction,
        "status": "CONFIRMED_BY_LATER_REVERSAL",
        "start_time_ms": start["ts"], "end_time_ms": end["ts"],
        "start_price": float(start["close"]), "extreme_price": float(extreme),
        "move_pips": abs(signed), "signed_move_pips": signed,
        "duration_bars": max(1, round((end["ts"] - start["ts"]) / frame_ms)),
        "reversal_threshold_price": threshold,
    }


def attach_parent_waves(medium: dict[str, Any], major: dict[str, Any]) -> dict[str, Any]:
    """Attach each H4 swing to its best-overlapping D1 parent interval."""
    import copy
    result = copy.deepcopy(medium)
    parents = [
        wave for wave in (major.get("waves") or [])
        if wave.get("status") == "CONFIRMED_BY_LATER_REVERSAL"
        and isinstance(wave.get("start_time_ms"), int)
        and isinstance(wave.get("end_time_ms"), int)
    ]
    for child in result.get("waves", []):
        c0, c1 = child.get("start_time_ms"), child.get("end_time_ms")
        if not isinstance(c0, int) or not isinstance(c1, int):
            child.update(parent_wave_id=None, parent_alignment="UNMAPPED_INVALID_CHILD_TIME")
            continue
        best = None
        best_overlap = 0
        for parent in parents:
            p0, p1 = parent["start_time_ms"], parent["end_time_ms"]
            overlap = max(0, min(c1, p1) - max(c0, p0))
            if overlap > best_overlap:
                best, best_overlap = parent, overlap
        if best is None:
            child.update(parent_wave_id=None, parent_alignment="UNMAPPED_NO_CONFIRMED_D1_PARENT")
            continue
        child["parent_wave_id"] = best["wave_id"]
        child["parent_direction"] = best["direction"]
        child["parent_alignment"] = (
            "ALIGNED_WITH_D1_PARENT" if child.get("direction") == best.get("direction")
            else "COUNTER_MOVE_WITHIN_D1_PARENT"
        )
        child["parent_time_overlap_ms"] = best_overlap
    result["parent_wave_linkage"] = "TEMPORAL_OVERLAP_HEURISTIC_NOT_CAUSAL"
    return result
