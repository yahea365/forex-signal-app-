"""Read-only market-structure diagnostics for ELIA QUANT Workspace.

This module is deliberately shadow-only: it never changes candidate direction,
entry, stop, targets, lifecycle, governance, or execution state.
"""
from __future__ import annotations

from math import isfinite
from typing import Any


def _value(row: Any, key: str) -> float | None:
    try:
        value = float(row.get(key) if isinstance(row, dict) else getattr(row, key))
        return value if isfinite(value) else None
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None


def _clean(rows: Any) -> list[dict[str, float]]:
    output: list[dict[str, float]] = []
    if not isinstance(rows, (list, tuple)):
        return output
    for row in rows:
        values = {key: _value(row, key) for key in ("open", "high", "low", "close")}
        if any(value is None or value <= 0 for value in values.values()):
            continue
        if values["high"] < max(values["open"], values["low"], values["close"]):
            continue
        if values["low"] > min(values["open"], values["high"], values["close"]):
            continue
        output.append({key: float(value) for key, value in values.items()})
    return output


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def _atr(rows: list[dict[str, float]], period: int = 14) -> float | None:
    if len(rows) < period + 1:
        return None
    ranges = []
    for index in range(len(rows) - period, len(rows)):
        current, previous = rows[index], rows[index - 1]["close"]
        ranges.append(max(current["high"] - current["low"],
                          abs(current["high"] - previous),
                          abs(current["low"] - previous)))
    value = sum(ranges) / len(ranges)
    return value if value > 0 and isfinite(value) else None


def _swings(rows: list[dict[str, float]], radius: int = 2) -> dict[str, list[float]]:
    highs: list[float] = []
    lows: list[float] = []
    for index in range(radius, len(rows) - radius):
        high = rows[index]["high"]
        low = rows[index]["low"]
        if all(high >= rows[j]["high"] for j in range(index - radius, index + radius + 1)
               if j != index):
            highs.append(high)
        if all(low <= rows[j]["low"] for j in range(index - radius, index + radius + 1)
               if j != index):
            lows.append(low)
    return {"highs": highs[-8:], "lows": lows[-8:]}


def _phase(rows: list[dict[str, float]], atr: float | None) -> dict[str, Any]:
    if len(rows) < 12:
        return {"state": "UNKNOWN", "impulse_direction": "UNKNOWN",
                "efficiency": None, "retracement_fraction": None}
    closes = [row["close"] for row in rows]
    window = closes[-12:]
    changes = [window[i] - window[i - 1] for i in range(1, len(window))]
    net = window[-1] - window[0]
    path = sum(abs(value) for value in changes)
    efficiency = abs(net) / max(path, 1e-12)
    direction = "BUY" if net > 0 else "SELL" if net < 0 else "NEUTRAL"
    threshold = max((atr or 0.0) * 1.5, abs(window[0]) * 1e-5)
    if abs(net) >= threshold and efficiency >= 0.55:
        state = "IMPULSE"
        retracement = 0.0
    else:
        recent = changes[-4:]
        opposing = sum(value < 0 for value in recent) if direction == "BUY" else sum(value > 0 for value in recent)
        if abs(net) >= threshold * 0.5 and opposing >= 3:
            state = "PULLBACK"
        elif efficiency < 0.25:
            state = "CONSOLIDATION"
        else:
            state = "TRANSITION"
        if direction == "BUY":
            extreme = max(window)
            retracement = max(0.0, (extreme - window[-1]) / max(extreme - min(window), 1e-12))
        elif direction == "SELL":
            extreme = min(window)
            retracement = max(0.0, (window[-1] - extreme) / max(max(window) - extreme, 1e-12))
        else:
            retracement = None
    return {"state": state, "impulse_direction": direction,
            "efficiency": round(efficiency, 4),
            "retracement_fraction": round(retracement, 4) if retracement is not None else None}


def _timeframe_analysis(rows: list[dict[str, float]]) -> dict[str, Any]:
    if not rows:
        return {"state": "WAIT", "usable_bars": 0}
    closes = [row["close"] for row in rows]
    last = closes[-1]
    e20, e50, e200 = (_ema(closes, period) for period in (20, 50, 200))
    swings = _swings(rows)
    atr = _atr(rows)
    phase = _phase(rows, atr)
    reversal_evidence = {"buy_sweep_reclaim": False, "sell_sweep_reclaim": False,
                         "lower_wick_fraction": None, "upper_wick_fraction": None}
    if len(rows) >= 9:
        last_bar = rows[-1]
        previous_window = rows[-9:-1]
        prior_low = min(row["low"] for row in previous_window)
        prior_high = max(row["high"] for row in previous_window)
        candle_range = max(last_bar["high"] - last_bar["low"], 1e-12)
        lower_wick = min(last_bar["open"], last_bar["close"]) - last_bar["low"]
        upper_wick = last_bar["high"] - max(last_bar["open"], last_bar["close"])
        lower_fraction = max(0.0, lower_wick / candle_range)
        upper_fraction = max(0.0, upper_wick / candle_range)
        reversal_evidence = {
            "buy_sweep_reclaim": bool(last_bar["low"] < prior_low
                                      and last_bar["close"] > prior_low
                                      and last_bar["close"] > last_bar["open"]
                                      and lower_fraction >= 0.30),
            "sell_sweep_reclaim": bool(last_bar["high"] > prior_high
                                       and last_bar["close"] < prior_high
                                       and last_bar["close"] < last_bar["open"]
                                       and upper_fraction >= 0.30),
            "lower_wick_fraction": round(lower_fraction, 4),
            "upper_wick_fraction": round(upper_fraction, 4),
        }
    trend = "UNKNOWN"
    if e20 is not None and e50 is not None:
        trend = "UP" if last > e20 > e50 else "DOWN" if last < e20 < e50 else "MIXED"
    return {
        "state": "READY" if len(rows) >= 20 else "PARTIAL",
        "usable_bars": len(rows),
        "last_close": round(last, 8),
        "ema20": round(e20, 8) if e20 is not None else None,
        "ema50": round(e50, 8) if e50 is not None else None,
        "ema200": round(e200, 8) if e200 is not None else None,
        "distance_to_ema20_atr": round((last - e20) / atr, 4) if e20 is not None and atr else None,
        "distance_to_ema50_atr": round((last - e50) / atr, 4) if e50 is not None and atr else None,
        "trend_context": trend,
        "reversal_evidence": reversal_evidence,
        "atr": round(atr, 8) if atr is not None else None,
        "recent_swing_highs": [round(x, 8) for x in swings["highs"]],
        "recent_swing_lows": [round(x, 8) for x in swings["lows"]],
        "phase": phase,
    }


def _classic_pivot(rows: list[dict[str, float]]) -> dict[str, float] | None:
    if len(rows) < 2:
        return None
    previous = rows[-2]
    pivot = (previous["high"] + previous["low"] + previous["close"]) / 3.0
    return {
        "pivot": round(pivot, 8),
        "r1": round(2.0 * pivot - previous["low"], 8),
        "s1": round(2.0 * pivot - previous["high"], 8),
        "r2": round(pivot + previous["high"] - previous["low"], 8),
        "s2": round(pivot - previous["high"] + previous["low"], 8),
    }


def _canonical_cycle(signal: dict[str, Any]) -> str:
    raw = str(signal.get("cycle") or signal.get("engine") or signal.get("type") or "SCALP").upper()
    if "MULTI" in raw or "POSITION" in raw or "DAY" in raw:
        return "MULTI_DAY"
    if "REVERSAL" in raw or "REVERSE" in raw:
        return "REVERSAL"
    if "SWING" in raw:
        return "SWING"
    return "SCALP"


def _candidate_review(signal: dict[str, Any], frames: dict[str, dict[str, Any]],
                      spread: float | None) -> dict[str, Any]:
    cycle = _canonical_cycle(signal)
    horizons = {
        "SCALP": ["M5", "M15", "H1"],
        "SWING": ["H1", "H4"],
        "MULTI_DAY": ["H4", "D1"],
        "REVERSAL": ["M15", "H1", "H4"],
    }
    selected = horizons[cycle]
    primary = selected[0]
    frame = frames.get(primary, {})
    entry = _value(signal, "entry")
    direction = str(signal.get("direction") or "").upper()
    atr = frame.get("atr")
    swings_high = frame.get("recent_swing_highs") or []
    swings_low = frame.get("recent_swing_lows") or []
    stop_candidate = target_candidate = None
    buffer = max((float(atr) * 0.15 if atr else 0.0),
                 (float(spread) * 1.5 if spread else 0.0))
    if entry is not None and direction == "BUY":
        supports = [x for x in swings_low if x < entry]
        resistances = [x for x in swings_high if x > entry]
        if supports:
            stop_candidate = round(max(supports) - buffer, 8)
        if resistances:
            target_candidate = round(min(resistances), 8)
    elif entry is not None and direction == "SELL":
        resistances = [x for x in swings_high if x > entry]
        supports = [x for x in swings_low if x < entry]
        if resistances:
            stop_candidate = round(min(resistances) + buffer, 8)
        if supports:
            target_candidate = round(max(supports), 8)
    return {
        "signal_id": signal.get("id") or signal.get("signal_id"),
        "cycle": cycle,
        "direction": direction or "UNKNOWN",
        "analysis_timeframes": selected,
        "timeframe_context": {
            tf: {
                "trend": (frames.get(tf) or {}).get("trend_context", "UNKNOWN"),
                "phase": ((frames.get(tf) or {}).get("phase") or {}).get("state", "UNKNOWN"),
                "state": (frames.get(tf) or {}).get("state", "WAIT"),
            } for tf in selected
        },
        "primary_trend_context": frame.get("trend_context", "UNKNOWN"),
        "primary_phase": (frame.get("phase") or {}).get("state", "UNKNOWN"),
        "entry_price": round(entry, 8) if entry is not None else None,
        "entry_distance_to_ema20_atr": (
            round((entry - frame["ema20"]) / atr, 4)
            if entry is not None and frame.get("ema20") is not None and atr else None
        ),
        "structural_stop_candidate": stop_candidate,
        "next_structure_target_candidate": target_candidate,
        "structural_buffer": round(buffer, 8),
        "assessment": "SHADOW_ONLY_NOT_A_FILTER",
        "signal_modified": False,
    }


def _opportunity_scan(frames: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank observable setup evidence; outputs are not live signals or probabilities."""
    definitions = {
        "SCALP": ["M5", "M15", "H1"],
        "SWING": ["H1", "H4"],
        "MULTI_DAY": ["H4", "D1"],
        "REVERSAL": ["M15", "H1", "H4"],
    }
    scans: list[dict[str, Any]] = []
    for cycle, timeframes in definitions.items():
        selected = [frames.get(tf, {}) for tf in timeframes]
        ready = all(frame.get("state") in ("READY", "PARTIAL") and frame.get("atr") is not None
                    for frame in selected)
        trends = [frame.get("trend_context", "UNKNOWN") for frame in selected]
        phases = [(frame.get("phase") or {}).get("state", "UNKNOWN") for frame in selected]
        observations: list[str] = []
        directional: list[dict[str, Any]] = []
        if ready:
            primary = selected[0]
            close = primary.get("last_close")
            atr = primary.get("atr")
            ema20 = primary.get("ema20")
            swings_high = primary.get("recent_swing_highs") or []
            swings_low = primary.get("recent_swing_lows") or []
            reversal = primary.get("reversal_evidence") or {}
            for direction in ("BUY", "SELL"):
                evidence: list[str] = []
                score = 0
                aligned_trend = all(
                    trend == ("UP" if direction == "BUY" else "DOWN")
                    for trend in trends if trend in ("UP", "DOWN")
                ) and any(trend in ("UP", "DOWN") for trend in trends)
                if aligned_trend:
                    evidence.append("MULTI_TIMEFRAME_TREND_ALIGNMENT")
                    score += 2
                if cycle == "SCALP":
                    if phases[0] == "PULLBACK" and (
                        primary.get("phase", {}).get("impulse_direction") ==
                        ("BUY" if direction == "BUY" else "SELL")
                    ):
                        evidence.append("M5_PULLBACK_IN_TREND_DIRECTION")
                        score += 2
                    if phases[0] == "IMPULSE" and (
                        primary.get("phase", {}).get("impulse_direction") == direction
                    ):
                        evidence.append("M5_ACTIVE_IMPULSE")
                        score += 1
                elif cycle == "SWING":
                    if phases[0] == "PULLBACK" and (
                        primary.get("phase", {}).get("impulse_direction") == direction
                    ):
                        evidence.append("H1_PULLBACK_IN_SWING_DIRECTION")
                        score += 2
                    if phases[0] == "IMPULSE" and primary.get("phase", {}).get("impulse_direction") == direction:
                        evidence.append("H1_SWING_IMPULSE")
                        score += 1
                elif cycle == "MULTI_DAY":
                    if phases[0] in ("PULLBACK", "CONSOLIDATION") and (
                        trends[0] == ("UP" if direction == "BUY" else "DOWN")
                    ):
                        evidence.append("H4_REENTRY_OR_BASE_IN_D1_CONTEXT")
                        score += 2
                    if trends[0] == trends[1] == ("UP" if direction == "BUY" else "DOWN"):
                        evidence.append("H4_D1_DIRECTIONAL_ALIGNMENT")
                        score += 2
                else:
                    sweep = reversal.get("buy_sweep_reclaim") if direction == "BUY" else reversal.get("sell_sweep_reclaim")
                    if sweep:
                        evidence.append("M15_LIQUIDITY_SWEEP_RECLAIM")
                        score += 3
                    if phases[0] == "TRANSITION":
                        evidence.append("M15_TRANSITION_PHASE")
                        score += 1
                    if trends[0] != trends[1] and "UNKNOWN" not in trends[:2]:
                        evidence.append("M15_H1_TREND_DIVERGENCE")
                        score += 1
                if close is not None and atr and ema20 is not None:
                    distance = (close - ema20) / atr
                    if abs(distance) <= 0.5:
                        evidence.append("PRICE_NEAR_EMA20_WITHIN_HALF_ATR")
                        score += 1
                else:
                    distance = None
                if close is not None and atr:
                    levels = swings_low if direction == "BUY" else swings_high
                    valid_levels = [level for level in levels
                                    if (level <= close if direction == "BUY" else level >= close)]
                    if valid_levels:
                        nearest = max(valid_levels) if direction == "BUY" else min(valid_levels)
                        level_distance = abs(close - nearest) / atr
                        if level_distance <= 0.5:
                            evidence.append("PRICE_NEAR_CONFIRMED_SWING_STRUCTURE")
                            score += 2
                    else:
                        level_distance = None
                else:
                    level_distance = None
                if evidence:
                    directional.append({
                        "direction": direction,
                        "evidence": evidence,
                        "evidence_score": score,
                        "score_is_probability": False,
                        "ema20_distance_atr": round(distance, 4) if distance is not None else None,
                        "nearest_swing_distance_atr": round(level_distance, 4) if level_distance is not None else None,
                        "state": "RESEARCH_CANDIDATE",
                    })
            if cycle == "SCALP":
                if phases[0] == "PULLBACK":
                    observations.append("M5_PULLBACK_PHASE")
                if phases[0] == "IMPULSE":
                    observations.append("M5_IMPULSE_PHASE")
                if trends[1] == trends[2] and trends[1] in ("UP", "DOWN"):
                    observations.append("M15_H1_TREND_ALIGNMENT")
            elif cycle == "SWING":
                if trends[0] == trends[1] and trends[0] in ("UP", "DOWN"):
                    observations.append("H1_H4_TREND_ALIGNMENT")
                if phases[0] == "PULLBACK":
                    observations.append("H1_PULLBACK_PHASE")
                if phases[0] == "IMPULSE":
                    observations.append("H1_IMPULSE_PHASE")
            elif cycle == "MULTI_DAY":
                if trends[0] == trends[1] and trends[0] in ("UP", "DOWN"):
                    observations.append("H4_D1_TREND_ALIGNMENT")
                if phases[0] in ("PULLBACK", "CONSOLIDATION"):
                    observations.append("H4_REENTRY_OR_BASE_PHASE")
            else:
                if reversal.get("buy_sweep_reclaim"):
                    observations.append("M15_BUY_SWEEP_RECLAIM_WITH_REJECTION_WICK")
                if reversal.get("sell_sweep_reclaim"):
                    observations.append("M15_SELL_SWEEP_RECLAIM_WITH_REJECTION_WICK")
                if trends[0] != trends[1] and "UNKNOWN" not in trends[:2]:
                    observations.append("M15_H1_TREND_DIVERGENCE")
                if phases[0] in ("TRANSITION", "PULLBACK"):
                    observations.append("M15_TRANSITION_OR_RETRACEMENT")
                if trends[1] != trends[2] and "UNKNOWN" not in trends[1:]:
                    observations.append("H1_H4_TREND_DIVERGENCE")
            if not observations:
                observations.append("NO_CLEAR_SETUP_PATTERN_IN_CURRENT_SNAPSHOT")
            state = "OBSERVATION_ONLY"
        else:
            state = "INSUFFICIENT_HISTORY"
        scans.append({
            "cycle": cycle,
            "analysis_timeframes": timeframes,
            "state": state,
            "trend_context": dict(zip(timeframes, trends)),
            "phase_context": dict(zip(timeframes, phases)),
            "observations": observations,
            "directional_candidates": directional,
            "candidate_count": len(directional),
            "is_live_signal": False,
            "is_win_probability": False,
            "is_filter": False,
        })
    return scans

def analyze_market_structure_shadow(
    bars_by_timeframe: dict[str, Any],
    signals: list[dict[str, Any]] | None = None,
    quote: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build multi-horizon structure diagnostics without touching live signals."""
    bars_by_timeframe = bars_by_timeframe if isinstance(bars_by_timeframe, dict) else {}
    frames = {
        timeframe: _timeframe_analysis(_clean(bars_by_timeframe.get(timeframe)))
        for timeframe in ("M5", "M15", "H1", "H4", "D1")
    }
    spread = None
    if isinstance(quote, dict):
        bid, ask = _value(quote, "bid"), _value(quote, "ask")
        if bid is not None and ask is not None and 0 < bid < ask:
            spread = ask - bid
    pivots = {
        timeframe: _classic_pivot(_clean(bars_by_timeframe.get(timeframe)))
        for timeframe in ("H1", "H4", "D1")
    }
    reviews = [
        _candidate_review(signal, frames, spread)
        for signal in (signals if isinstance(signals, list) else [])
        if isinstance(signal, dict)
    ]
    return {
        "state": "SHADOW_DIAGNOSTICS",
        "signal_families": ["SCALP", "SWING", "MULTI_DAY", "REVERSAL"],
        "opportunity_scan": _opportunity_scan(frames),
        "timeframes": frames,
        "classic_pivots": pivots,
        "candidate_reviews": reviews,
        "spread_price": round(spread, 8) if spread is not None else None,
        "baseline_signals_modified": False,
        "signal_gating_enabled": False,
        "execution_enabled": False,
        "warning": "این خروجی فقط ارزیابی پژوهشی است؛ حدضرر/هدف پیشنهادی را جایگزین سطوح زنده نمی‌کند.",
    }
