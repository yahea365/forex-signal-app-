#!/usr/bin/env python3
"""Experimental signal engine v3: structure, liquidity, regime and cost-aware confluence.

This engine is a parallel research candidate. It never places orders and never
claims calibrated win probabilities. It wraps v2's conservative entry gates,
then applies additional, separately testable context checks.
"""
from __future__ import annotations

from copy import deepcopy
from statistics import median
from typing import Any
import math

import signal_engine_v2
from signal_engine_v1 import _wait, validate_bars, indicators, atr_adx, trend
from market_context_v1 import _pivots, market_structure, false_breakout, macd_state

PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001}
MIN_TECHNICAL_SCORE = 72


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _session(hour: int) -> str:
    if 0 <= hour < 7:
        return "ASIA"
    if 7 <= hour < 12:
        return "LONDON"
    if 12 <= hour < 16:
        return "LONDON_NEW_YORK_OVERLAP"
    if 16 <= hour < 21:
        return "NEW_YORK"
    return "LATE_SESSION"


def _structure_event(rows: list[dict[str, Any]], atr: float,
                     structure: dict[str, Any]) -> dict[str, Any]:
    highs, lows = _pivots(rows, left=3, right=3)
    last = rows[-1]
    close = float(last["close"])
    pivot_high = float(highs[-1][1]) if highs else None
    pivot_low = float(lows[-1][1]) if lows else None
    state = str(structure.get("state", "UNKNOWN"))
    event = "NONE"
    if atr > 0 and pivot_high is not None and close > pivot_high + 0.05 * atr:
        event = "BULLISH_BOS" if state != "BEARISH" else "BULLISH_CHOCH"
    elif atr > 0 and pivot_low is not None and close < pivot_low - 0.05 * atr:
        event = "BEARISH_BOS" if state != "BULLISH" else "BEARISH_CHOCH"
    return {
        "event": event,
        "last_confirmed_pivot_high": pivot_high,
        "last_confirmed_pivot_low": pivot_low,
        "confirmed_pivot_count": len(highs) + len(lows),
        "method": "3-left/3-right confirmed pivots; closed candles only",
    }


def _liquidity_sweep(rows: list[dict[str, Any]], atr: float) -> dict[str, Any]:
    highs, lows = _pivots(rows, left=3, right=3)
    last = rows[-1]
    high, low = float(last["high"]), float(last["low"])
    op, close = float(last["open"]), float(last["close"])
    span = max(high - low, 1e-12)
    upper_wick = high - max(op, close)
    lower_wick = min(op, close) - low
    bearish = bool(highs and atr > 0 and high > float(highs[-1][1]) + 0.05 * atr
                   and close < float(highs[-1][1]) and upper_wick / span >= 0.25)
    bullish = bool(lows and atr > 0 and low < float(lows[-1][1]) - 0.05 * atr
                   and close > float(lows[-1][1]) and lower_wick / span >= 0.25)
    direction = "BULLISH" if bullish else "BEARISH" if bearish else "NONE"
    return {
        "direction": direction,
        "bullish_sweep": bullish,
        "bearish_sweep": bearish,
        "reference_high": float(highs[-1][1]) if highs else None,
        "reference_low": float(lows[-1][1]) if lows else None,
        "method": "wick through a previously confirmed pivot followed by close back inside",
    }


def _volatility_regime(rows: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    atrs, adxs = atr_adx(rows)
    valid = [float(x) for x in atrs[-51:-1] if x is not None and _finite(x) and float(x) > 0]
    current = float(atrs[-1]) if atrs and atrs[-1] is not None else None
    baseline = median(valid) if valid else None
    ratio = current / baseline if current is not None and baseline else None
    adx = float(adxs[-1]) if adxs and adxs[-1] is not None else None
    if ratio is None:
        regime = "UNKNOWN"
    elif ratio >= 2.5:
        regime = "EXTREME_HIGH"
    elif ratio >= 1.5:
        regime = "HIGH"
    elif ratio <= 0.50:
        regime = "VERY_LOW"
    elif ratio <= 0.70:
        regime = "LOW"
    else:
        regime = "NORMAL"
    # Extreme volatility is a hard stop; ordinary high volatility is disclosed,
    # not automatically rejected. The thresholds are research guardrails.
    blocked = regime in ("EXTREME_HIGH", "VERY_LOW")
    return {
        "regime": regime,
        "atr_current": current,
        "atr_median_previous_50": baseline,
        "atr_ratio": round(ratio, 3) if ratio is not None else None,
        "adx": round(adx, 2) if adx is not None else None,
        "blocked": blocked,
        "mode": mode,
    }


def _forecast_context(side: str | None, structure_event: dict[str, Any],
                      structure: dict[str, Any], trends: dict[str, Any],
                      sweep: dict[str, Any]) -> dict[str, Any]:
    directional = [trends.get(tf) for tf in ("H1", "H4", "D1")]
    up = sum(x == "BUY" for x in directional)
    down = sum(x == "SELL" for x in directional)
    if up > down:
        bias = "BULLISH"
    elif down > up:
        bias = "BEARISH"
    elif structure.get("state") == "BULLISH":
        bias = "BULLISH"
    elif structure.get("state") == "BEARISH":
        bias = "BEARISH"
    else:
        bias = "NEUTRAL"
    return {
        "directional_bias": bias,
        "candidate_side": side,
        "structure_event": structure_event.get("event", "NONE"),
        "liquidity_sweep": sweep.get("direction", "NONE"),
        "higher_timeframe_votes": {"bullish": up, "bearish": down, "neutral_or_unknown": 3-up-down},
        "scenarios": [
            {"scenario": "BULLISH_CONTINUATION_OR_REVERSAL", "probability": None},
            {"scenario": "BEARISH_CONTINUATION_OR_REVERSAL", "probability": None},
            {"scenario": "RANGE_OR_NO_TRADE", "probability": None},
        ],
        "calibration_status": "NOT_CALIBRATED",
        "note": "احتمال عددی تا زمان کالیبراسیون روی داده مستقل و ثبت forward-paper نمایش داده نمی‌شود.",
    }


def analyze(payload: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one candidate with v2 safety gates plus v3 independent confluence."""
    try:
        base = signal_engine_v2.analyze(payload)
    except Exception as exc:
        return _wait(f"موتور پایه پاسخ معتبر نداد؛ سیگنال مسدود شد ({type(exc).__name__})") | {
            "strategy_version": "signal-engine-v3.0-experimental",
            "comparison_status": "V3_WAIT",
            "execution_enabled": False,
        }
    result = deepcopy(base) if isinstance(base, dict) else _wait("خروجی موتور پایه معتبر نیست")
    mode = str(payload.get("mode", "SCALP")).upper()
    symbol = str(payload.get("symbol", "")).upper().replace("/", "")
    timeframe = "M15" if mode == "SCALP" else "H1"
    if symbol not in PIP or mode not in ("SCALP", "SWING"):
        return _wait("نماد یا حالت تحلیل پشتیبانی نمی‌شود") | {"strategy_version": "signal-engine-v3.0"}
    try:
        bars = payload.get("bars")
        if not isinstance(bars, dict):
            raise ValueError("bar map missing")
        rows = validate_bars(bars.get(timeframe), timeframe, payload.get("now_ms"))
        structure = market_structure(rows)
        breakout = false_breakout(rows)
        ind = indicators(rows)
        atr = float(ind.get("atr") or 0)
        if atr <= 0 or not _finite(atr):
            raise ValueError("ATR unavailable")
        event = _structure_event(rows, atr, structure)
        sweep = _liquidity_sweep(rows, atr)
        volatility = _volatility_regime(rows, mode)
        macd = macd_state(rows)
    except Exception as exc:
        return _wait(f"تحلیل تکمیلی موتور ۳ کامل نشد؛ سیگنال مسدود شد ({type(exc).__name__})") | {
            "strategy_version": "signal-engine-v3.0",
            "comparison_status": "V3_WAIT",
        }

    side = result.get("side") if result.get("status") == "SIGNAL" else None
    trends = result.get("trends") if isinstance(result.get("trends"), dict) else {}
    dxy = payload.get("dxy_trend", "unknown")
    dxy_conflict = side in ("BUY", "SELL") and dxy == side
    higher_conflicts = sum(
        1 for tf in ("H1", "H4", "D1")
        if trends.get(tf) in ("BUY", "SELL") and side in ("BUY", "SELL") and trends.get(tf) != side
    )
    sweep_conflict = bool(
        side == "BUY" and sweep["direction"] == "BEARISH"
        or side == "SELL" and sweep["direction"] == "BULLISH"
    )
    pullback_status = ((result.get("market_context") or {}).get("pullback") or {}).get("status", "UNKNOWN")
    quote = payload.get("quote") or {}
    try:
        spread_pips = (float(quote["ask"]) - float(quote["bid"])) / PIP[symbol]
    except (KeyError, TypeError, ValueError):
        spread_pips = None
    first_target = (result.get("take_profits") or [None])[0]
    entry = result.get("entry")
    target_distance_pips = None
    spread_to_target = None
    if first_target is not None and entry is not None and spread_pips is not None:
        target_distance_pips = abs(float(first_target) - float(entry)) / PIP[symbol]
        spread_to_target = spread_pips / target_distance_pips if target_distance_pips > 0 else None

    penalties = {
        "dxy_opposition": 8 if dxy_conflict else 0,
        "higher_timeframe_conflict": min(8, higher_conflicts * 4),
        "liquidity_sweep_opposition": 7 if sweep_conflict else 0,
        "unconfirmed_pullback": 3 if pullback_status not in ("CONFIRMED", "NO_NEARBY_ZONE") else 0,
        "spread_to_target": 6 if spread_to_target is not None and spread_to_target > 0.20 else 0,
        "extreme_volatility": 6 if volatility["regime"] in ("HIGH", "LOW") else 0,
    }
    total_penalty = sum(penalties.values())
    base_score = int(result.get("score", 0) or 0)
    technical_score = max(0, base_score - total_penalty)
    hard_blockers = []
    if volatility["blocked"]:
        hard_blockers.append("رژیم نوسان بسیار شدید یا بسیار کم است")
    if breakout.get("detected") and side in ("BUY", "SELL") and (
        (side == "BUY" and breakout.get("direction") == "UP")
        or (side == "SELL" and breakout.get("direction") == "DOWN")
    ):
        hard_blockers.append("شکست جعلی در جهت سیگنال شناسایی شد")
    if spread_to_target is not None and spread_to_target > 0.30:
        hard_blockers.append("هزینه اسپرد نسبت به هدف اول بیش از حد است")
    if side in ("BUY", "SELL"):
        stop = result.get("stop_loss")
        try:
            stop_distance_atr = abs(float(entry) - float(stop)) / atr
        except (TypeError, ValueError):
            stop_distance_atr = None
        if stop_distance_atr is None or not 0.75 <= stop_distance_atr <= 3.0:
            hard_blockers.append("فاصله حد ضرر با ATR خارج از محدوده کنترل ریسک است")
    else:
        stop_distance_atr = None

    context = {
        "timeframe": timeframe,
        "structure": structure,
        "structure_event": event,
        "liquidity_sweep": sweep,
        "false_breakout": breakout,
        "macd": macd,
        "volatility": volatility,
        "dxy": {"trend": dxy, "opposes_candidate": dxy_conflict},
        "cost": {
            "spread_pips": round(spread_pips, 3) if spread_pips is not None else None,
            "first_target_distance_pips": round(target_distance_pips, 2) if target_distance_pips is not None else None,
            "spread_to_first_target_ratio": round(spread_to_target, 4) if spread_to_target is not None else None,
        },
        "score_components": {
            "base_engine_score": base_score,
            "penalties": penalties,
            "total_penalty": total_penalty,
            "technical_score": technical_score,
            "label": "TECHNICAL_CONFLUENCE_NOT_WIN_PROBABILITY",
        },
        "higher_timeframe_conflicts": higher_conflicts,
        "pullback_status": pullback_status,
        "hard_blockers": hard_blockers,
        "stop_distance_atr": round(stop_distance_atr, 3) if stop_distance_atr is not None else None,
        "session_utc": _session((int(payload["now_ms"]) // 3_600_000) % 24),
    }
    result["market_context_v3"] = context
    result["forecast_v3"] = _forecast_context(side, event, structure, trends, sweep)
    result["score_v3"] = technical_score
    result["strategy_version"] = "signal-engine-v3.0-experimental"
    result["execution_enabled"] = False
    result["probability_note"] = "امتیاز فنی احتمال آماری برد نیست؛ احتمال‌ها تا کالیبراسیون مستقل عمداً خالی هستند."

    if result.get("status") != "SIGNAL":
        result["comparison_status"] = "V3_WAIT"
        return result
    if hard_blockers:
        return _wait("؛ ".join(hard_blockers)) | {
            "market_context_v3": context,
            "forecast_v3": result["forecast_v3"],
            "score_v3": technical_score,
            "strategy_version": "signal-engine-v3.0-experimental",
            "comparison_status": "V3_BLOCKED",
            "execution_enabled": False,
        }
    if technical_score < MIN_TECHNICAL_SCORE:
        return _wait("امتیاز همگرایی موتور ۳ پس از جریمه ریسک به حداقل پذیرش نرسید") | {
            "market_context_v3": context,
            "forecast_v3": result["forecast_v3"],
            "score_v3": technical_score,
            "strategy_version": "signal-engine-v3.0-experimental",
            "comparison_status": "V3_BLOCKED",
            "execution_enabled": False,
        }
    result["comparison_status"] = "V3_SIGNAL"
    result["score_note"] = "امتیاز موتور ۳ فقط امتیاز همگرایی فنی است و احتمال برد نیست."
    return result
