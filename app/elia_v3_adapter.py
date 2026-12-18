"""Adapter from the audited read-only FX snapshot to the independent ELIA QUANT engines."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

try:
    from quant_lab.market_structure_shadow import analyze_market_structure_shadow
except ImportError:
    from .quant_lab.market_structure_shadow import analyze_market_structure_shadow

try:
    from elia_ai_engine_v3 import Bar, MarketSnapshot, analyze
except ImportError:  # package-style import
    from .elia_ai_engine_v3 import Bar, MarketSnapshot, analyze
from signal_engine_v1 import validate_bars, DataError
from market_context_gate_v1 import validate_dxy_context, evaluate_news_context
try:
    from forward_math_candle_engine_v1 import analyze_multitimeframe_forward_math
except ImportError:
    from .forward_math_candle_engine_v1 import analyze_multitimeframe_forward_math
try:
    from elia_eight_core import attach_eight_core
except ImportError:
    from .elia_eight_core import attach_eight_core
try:
    from news_signal_context_v1 import build_news_signal_context
except ImportError:
    from ..news_signal_context_v1 import build_news_signal_context
try:
    from quant_lab.fx_moe_signals import enrich_fx_moe
except ImportError:
    from .quant_lab.fx_moe_signals import enrich_fx_moe
try:
    from quant_lab.signal_governance import (assess_signal, classify_signal_clusters,
        unresolved_high_impact_news, ewma_return_volatility)
except ImportError:
    from .quant_lab.signal_governance import (assess_signal, classify_signal_clusters,
        unresolved_high_impact_news, ewma_return_volatility)
try:
    from quant_lab.usdjpy_signals import analyze_usdjpy
except ImportError:
    from .quant_lab.usdjpy_signals import analyze_usdjpy
try:
    from quant_lab.eu_gu_research_overlay import analyze_eu_gu_overlay
except ImportError:
    from .quant_lab.eu_gu_research_overlay import analyze_eu_gu_overlay
try:
    from quant_lab.meta_controller import apply_meta_controller
except ImportError:
    from .quant_lab.meta_controller import apply_meta_controller
try:
    from quant_lab.portfolio_intelligence import (
        apply_regime_and_volatility, apply_correlation_and_trade_management,
    )
except ImportError:
    from .quant_lab.portfolio_intelligence import (
        apply_regime_and_volatility, apply_correlation_and_trade_management,
    )

TIMEFRAMES = {"M5": "m5", "M15": "m15", "H1": "h1", "H4": "h4", "D1": "d1"}
SUPPORTED_SYMBOLS = ("EURUSD", "GBPUSD", "USDJPY")


def _bars(snapshot: dict[str, Any], symbol: str, tf: str, now_ms: int) -> list[Bar]:
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get(tf))
    try:
        rows = validate_bars(raw, tf, now_ms)
    except (DataError, TypeError, ValueError):
        return []
    raw_volume = {}
    if isinstance(raw, list):
        for row in raw:
            if isinstance(row, dict):
                try:
                    raw_volume[int(row.get("ts", row.get("timestamp")))] = row.get(
                        "volume", row.get("tick_volume")
                    )
                except (TypeError, ValueError, OverflowError):
                    continue
    output = []
    for row in rows:
        volume = raw_volume.get(int(row["ts"]))
        try:
            volume = float(volume) if volume is not None else None
            if volume is not None and (not (volume > 0) or not __import__("math").isfinite(volume)):
                volume = None
        except (TypeError, ValueError, OverflowError):
            volume = None
        output.append(Bar(
            time=str(row["ts"]), open=row["open"], high=row["high"],
            low=row["low"], close=row["close"], volume=volume
        ))
    return output



def _adaptive_scalp_levels(signal: dict[str, Any], bars: list[Bar],
                           news: dict[str, Any], now_ms: int) -> dict[str, Any]:
    """Set scalp-only candle/ATR-based levels; never uses lot size or cash targets."""
    if str(signal.get("engine") or signal.get("cycle") or "").upper() != "SCALP":
        return {"applied": False, "reason": "NON_SCALP"}
    direction = str(signal.get("direction") or "").upper()
    if direction not in ("BUY", "SELL") or len(bars) < 15:
        return {"applied": False, "reason": "INSUFFICIENT_CLOSED_CANDLES"}
    try:
        entry = float(signal["entry"])
        stop = float(signal["stop_loss"])
        targets = [float(value) for value in (signal.get("take_profits") or [])]
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"applied": False, "reason": "INVALID_BASE_LEVELS"}
    if entry <= 0 or not targets:
        return {"applied": False, "reason": "INVALID_BASE_LEVELS"}

    true_ranges = []
    for index in range(len(bars) - 14, len(bars)):
        bar = bars[index]
        previous_close = bars[index - 1].close
        true_ranges.append(max(bar.high - bar.low,
                               abs(bar.high - previous_close),
                               abs(bar.low - previous_close)))
    atr = sum(true_ranges) / len(true_ranges)
    if atr <= 0:
        return {"applied": False, "reason": "ATR_UNAVAILABLE"}
    # Blend ATR with EWMA log-return volatility. The larger realized-volatility
    # estimate sets a floor so stops are not artificially tight in volatility bursts.
    ewma_sigma = ewma_return_volatility([float(bar.close) for bar in bars])
    ewma_move = entry * ewma_sigma * (14 ** 0.5) if ewma_sigma is not None else 0.0
    volatility_floor = max(atr, ewma_move)

    event_nearby = False
    events = news.get("events") if isinstance(news, dict) else []
    if isinstance(events, list):
        for event in events:
            if not isinstance(event, dict) or str(event.get("impact") or "").lower() != "high":
                continue
            try:
                event_ms = int(event.get("event_at_ms") or event.get("timestamp_ms") or event.get("ts") or 0)
            except (TypeError, ValueError, OverflowError):
                continue
            if event_ms and -15 * 60_000 <= event_ms - now_ms <= 30 * 60_000:
                event_nearby = True
                break

    recent_ranges = sorted(max(0.0, bar.high - bar.low) for bar in bars[-7:])
    median_range = recent_ranges[len(recent_ranges) // 2] if recent_ranges else atr
    volatility_ratio = atr / max(median_range, atr * 0.25, 1e-12)
    volatility_buffer = min(0.08, max(0.0, volatility_ratio - 1.0) * 0.04)
    event_buffer = 0.08 if event_nearby else 0.0
    stop_floor = volatility_floor * (1.00 + volatility_buffer + event_buffer)
    target_floor = volatility_floor * (1.35 + volatility_buffer + event_buffer)

    sign = 1.0 if direction == "BUY" else -1.0
    base_stop_distance = abs(entry - stop)
    base_target_distances = [abs(value - entry) for value in targets]
    event_multiplier = 1.08 if event_nearby else 1.0
    stop_distance = max(base_stop_distance * event_multiplier, stop_floor)
    target_distances = [max(distance * event_multiplier, target_floor)
                        for distance in base_target_distances]
    signal["stop_loss"] = round(entry - sign * stop_distance, 8)
    signal["take_profits"] = [round(entry + sign * distance, 8) for distance in target_distances]
    result = {
        "applied": True,
        "method": "CLOSED_M5_ATR14_CANDLE_RANGE",
        "atr": round(atr, 8),
        "ewma_log_return_sigma": round(ewma_sigma, 8) if ewma_sigma is not None else None,
        "ewma_move_floor": round(ewma_move, 8),
        "volatility_floor": round(volatility_floor, 8),
        "risk_model": "MAX_ATR14_AND_EWMA_LOG_RETURN_SIGMA_SQRT14",
        "volatility_ratio": round(volatility_ratio, 4),
        "high_impact_event_nearby": event_nearby,
        "stop_distance": round(stop_distance, 8),
        "target_distances": [round(value, 8) for value in target_distances],
        "cash_target_used": False,
        "lot_size_used": False,
    }
    signal["risk_model"] = result
    return result


def _cycle_timeout_for_signal(signal: dict[str, Any]) -> tuple[str, int]:
    """Normalize engine aliases to independent SCALP/SWING/MULTI_DAY/REVERSAL lifetimes."""
    raw_cycle = str(signal.get("cycle") or signal.get("engine") or "SCALP").upper()
    if "MULTI" in raw_cycle or "POSITION" in raw_cycle:
        return "MULTI_DAY", 7 * 24 * 60
    if "SWING" in raw_cycle:
        return "SWING", 2 * 24 * 60
    if "REVERSAL" in raw_cycle:
        return "REVERSAL", 240
    return "SCALP", 90



def _apply_market_structure_levels(signal: dict[str, Any], review: dict[str, Any] | None,
                                  spread_price: float | None, symbol: str) -> dict[str, Any]:
    """Apply confirmed structure levels only when geometry and spread guards pass."""
    import math
    audit = {"state": "NOT_APPLIED", "reason": "NO_MATCHED_STRUCTURE_REVIEW",
             "method": "CONFIRMED_SWING_STRUCTURE_WITH_GEOMETRY_GUARDS",
             "execution_enabled": False}
    signal["market_structure_live_overlay"] = audit
    if not isinstance(review, dict):
        return signal
    direction = str(signal.get("direction") or "").upper()
    if direction not in ("BUY", "SELL"):
        audit["reason"] = "INVALID_DIRECTION"
        return signal
    try:
        entry = float(signal["entry"])
        old_stop = float(signal["stop_loss"])
        old_targets = [float(x) for x in (signal.get("take_profits") or [])]
        stop = float(review["structural_stop_candidate"])
        target = float(review["next_structure_target_candidate"])
        values = [entry, old_stop, stop, target, *old_targets]
        if not old_targets or not all(math.isfinite(x) and x > 0 for x in values):
            raise ValueError("invalid prices")
    except (KeyError, TypeError, ValueError, OverflowError):
        audit["reason"] = "MISSING_OR_INVALID_STRUCTURAL_LEVELS"
        return signal
    buy = direction == "BUY"
    if not ((stop < entry < target) if buy else (target < entry < stop)):
        audit["reason"] = "STRUCTURAL_LEVELS_NOT_DIRECTIONAL"
        return signal
    if not ((old_stop < entry and all(x > entry for x in old_targets)) if buy
            else (old_stop > entry and all(x < entry for x in old_targets))):
        audit["reason"] = "ORIGINAL_LEVELS_NOT_DIRECTIONAL"
        return signal
    risk = abs(entry - old_stop)
    new_risk = abs(entry - stop)
    reward = abs(old_targets[0] - entry)
    new_reward = abs(target - entry)
    if risk <= 0 or reward <= 0:
        audit["reason"] = "ORIGINAL_GEOMETRY_INVALID"
        return signal
    risk_ratio = new_risk / risk
    if not 0.75 <= risk_ratio <= 1.25:
        audit.update({"reason": "STRUCTURAL_RISK_OUTSIDE_75_125_PERCENT",
                      "risk_ratio": round(risk_ratio, 4)})
        return signal
    if new_reward < reward * 0.90:
        audit["reason"] = "STRUCTURAL_TARGET_SHRINKS_REWARD"
        return signal
    spread = max(0.0, float(spread_price or 0.0))
    if new_reward < max(spread * 3.0, 1e-12):
        audit["reason"] = "STRUCTURAL_TARGET_TOO_CLOSE_TO_SPREAD"
        return signal
    rr = new_reward / new_risk
    if rr < 1.15:
        audit.update({"reason": "STRUCTURAL_REWARD_RISK_BELOW_1_15",
                      "reward_risk": round(rr, 4)})
        return signal
    farther = [x for x in old_targets if (x > target if buy else x < target)]
    targets = [target] + sorted(set(farther), reverse=not buy)
    signal["stop_loss"] = round(stop, 8)
    signal["take_profits"] = [round(x, 8) for x in targets[:3]]
    audit.update({
        "state": "APPLIED", "reason": "STRUCTURAL_LEVELS_PASSED_GEOMETRY_AND_SPREAD_GUARDS",
        "original_stop_loss": round(old_stop, 8), "structural_stop_loss": round(stop, 8),
        "original_take_profits": old_targets, "structural_take_profit_1": round(target, 8),
        "risk_ratio_vs_original": round(risk_ratio, 4), "structural_reward_risk": round(rr, 4),
        "spread_price": round(spread, 8), "cycle": str(signal.get("cycle") or "").upper(),
        "execution_enabled": False,
    })
    signal["market_structure_live_overlay"] = audit
    return signal

def _repair_usdjpy_directional_levels(signal: dict[str, Any], symbol: str) -> dict[str, Any]:
    """Repair inverted USDJPY stop/target geometry at the final signal boundary.

    The repair is deterministic: it preserves each supplied absolute price
    distance, mirrors a level to the correct side of entry, and enforces the
    existing one-pip minimum. It does not estimate pip value, position size,
    or authorize execution. Malformed levels are left for the integrity guard
    to quarantine rather than guessed.
    """
    if str(symbol).upper().replace("/", "") != "USDJPY":
        return signal
    import math

    direction = str(signal.get("direction") or "").upper()
    if direction not in ("BUY", "SELL"):
        return signal
    try:
        entry = round(float(signal.get("entry")), 3)
        stop = round(float(signal.get("stop_loss")), 3)
        if not (math.isfinite(entry) and math.isfinite(stop) and entry > 0 and stop > 0):
            return signal
    except (TypeError, ValueError, OverflowError):
        return signal

    original_stop = stop
    original_targets = signal.get("take_profits")
    try:
        targets = [round(float(value), 3) for value in original_targets]
        if not 1 <= len(targets) <= 3 or any(
            not math.isfinite(value) or value <= 0 for value in targets
        ):
            return signal
    except (TypeError, ValueError, OverflowError):
        return signal

    repaired = []
    reasons = []
    stop_is_wrong_side = stop <= entry if direction == "SELL" else stop >= entry
    stop_distance = max(abs(entry - stop), 0.01)
    if stop_is_wrong_side or abs(entry - stop) < 0.01:
        stop = round(entry + stop_distance if direction == "SELL"
                     else entry - stop_distance, 3)
        if stop == entry:
            stop = round(entry + 0.01 if direction == "SELL" else entry - 0.01, 3)
        reasons.append("STOP_LOSS_MIRRORED_TO_PROTECTIVE_SIDE")

    target_wrong_side = any(
        value >= entry if direction == "SELL" else value <= entry
        for value in targets
    )
    expected_targets = sorted(targets, reverse=(direction == "SELL"))
    target_order_invalid = targets != expected_targets
    if target_wrong_side or target_order_invalid:
        distances = sorted(max(abs(entry - value), 0.01) for value in targets)
        targets = [
            round(entry - distance if direction == "SELL" else entry + distance, 3)
            for distance in distances
        ]
        reasons.append("TAKE_PROFITS_NORMALIZED_TO_DIRECTION")

    signal["entry"] = entry
    signal["stop_loss"] = stop
    signal["take_profits"] = targets
    signal["pip_size"] = 0.01
    signal["price_decimals"] = 3
    signal["directional_level_repair"] = {
        "state": "REPAIRED" if reasons else "NOT_REQUIRED",
        "reasons": reasons,
        "original_stop_loss": original_stop,
        "original_take_profits": original_targets,
        "final_stop_loss": stop,
        "final_take_profits": list(targets),
        "minimum_stop_distance_price": 0.01,
        "execution_enabled": False,
    }
    if reasons:
        governance = signal.get("governance")
        if not isinstance(governance, dict):
            governance = {}
            signal["governance"] = governance
        warnings = list(governance.get("warnings") or [])
        warnings.append("USDJPY_DIRECTIONAL_LEVELS_REPAIRED")
        governance["warnings"] = list(dict.fromkeys(str(x) for x in warnings))
    return signal


def _apply_pair_eligibility_guard(
    signal: dict[str, Any], symbol: str, quote: dict[str, Any] | None = None,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Run a per-candidate USDJPY price/quote integrity audit before Meta review.

    A valid calculation is eligible for signal history and Meta review only;
    this function never authorizes broker execution.
    """
    if str(symbol).upper().replace("/", "") != "USDJPY":
        return signal

    import math

    errors: list[str] = []
    quote = quote if isinstance(quote, dict) else {}
    source = str(quote.get("source") or "").strip()
    targets: list[float] = []
    try:
        bid, ask = float(quote.get("bid")), float(quote.get("ask"))
        quote_ts = int(quote.get("ts"))
        age_ms = int(now_ms or 0) - quote_ts
        if not (math.isfinite(bid) and math.isfinite(ask) and 0 < bid < ask):
            errors.append("INVALID_BID_ASK")
        if not source or source.lower() == "unknown":
            errors.append("UNATTRIBUTED_QUOTE")
        if not now_ms or age_ms < 0 or age_ms > 90_000:
            errors.append("STALE_OR_FUTURE_QUOTE")
    except (TypeError, ValueError, OverflowError):
        bid, ask, age_ms = 0.0, 0.0, None
        errors.append("INVALID_BID_ASK_METADATA")

    # JPY quote convention: one pip is 0.01 and prices are normalized to 3 decimals.
    for field in ("entry", "stop_loss"):
        try:
            value = float(signal.get(field))
            if not math.isfinite(value) or value <= 0:
                raise ValueError(field)
            signal[field] = round(value, 3)
        except (TypeError, ValueError, OverflowError):
            errors.append("INVALID_" + field.upper())

    try:
        targets = signal.get("take_profits")
        if not isinstance(targets, list) or not 1 <= len(targets) <= 3:
            raise ValueError("targets")
        normalized_targets = [round(float(value), 3) for value in targets]
        if any(not math.isfinite(value) or value <= 0 for value in normalized_targets):
            raise ValueError("target values")
        targets = normalized_targets
        signal["take_profits"] = normalized_targets
    except (TypeError, ValueError, OverflowError):
        targets = []
        errors.append("INVALID_TAKE_PROFITS")

    direction = str(signal.get("direction") or "").upper()
    entry = signal.get("entry")
    stop = signal.get("stop_loss")
    if direction not in ("BUY", "SELL"):
        errors.append("INVALID_DIRECTION")
    elif isinstance(entry, (int, float)) and isinstance(stop, (int, float)) and isinstance(targets, list):
        if (direction == "BUY" and (stop >= entry or any(x <= entry for x in targets)
                                    or targets != sorted(targets))):
            errors.append("INVALID_BUY_LEVEL_ORDER")
        if (direction == "SELL" and (stop <= entry or any(x >= entry for x in targets)
                                     or targets != sorted(targets, reverse=True))):
            errors.append("INVALID_SELL_LEVEL_ORDER")
        if abs(entry - stop) < 0.01:
            errors.append("STOP_DISTANCE_BELOW_ONE_PIP")

    for field, expected in (("pip_size", 0.01), ("price_decimals", 3)):
        if signal.get(field) is not None and signal.get(field) != expected:
            errors.append("INVALID_" + field.upper())
    risk_model = signal.get("risk_model")
    if isinstance(risk_model, dict) and risk_model.get("pip_size") is not None:
        try:
            if abs(float(risk_model["pip_size"]) - 0.01) > 1e-12:
                errors.append("INVALID_RISK_MODEL_PIP_SIZE")
        except (TypeError, ValueError, OverflowError):
            errors.append("INVALID_RISK_MODEL_PIP_SIZE")

    governance = signal.get("governance")
    if not isinstance(governance, dict):
        governance = {}
        signal["governance"] = governance
    warnings = [str(x) for x in (governance.get("warnings") or [])
                if str(x) != "USDJPY_CALCULATION_QUARANTINE"]
    if errors:
        warnings.append("USDJPY_CALCULATION_QUARANTINE")
    governance["warnings"] = list(dict.fromkeys(warnings))

    pip_size = 0.01
    spread_pips = round((ask - bid) / pip_size, 3) if bid > 0 and ask > bid else None
    signal["pip_size"] = pip_size
    signal["price_decimals"] = 3
    signal["usd_jpy_calculation_audit"] = {
        "state": "FAILED" if errors else "PASSED",
        "errors": list(dict.fromkeys(errors)),
        "pip_size": pip_size,
        "price_decimals": 3,
        "spread_pips": spread_pips,
        "quote_age_ms": age_ms,
        "quote_source": source if source else None,
        "execution_enabled": False,
    }
    signal["usd_jpy_eligibility"] = {
        "state": "QUARANTINED" if errors else "ELIGIBLE_FOR_META_REVIEW",
        "accepted_for_signal_history": not errors,
        "reason": ";".join(dict.fromkeys(errors)) if errors else "PRICE_MATH_AND_FRESH_QUOTE_VALIDATED",
        "execution_enabled": False,
    }
    return signal


def _swing_reversal_confirmation(direction: str, h1: list[Bar], h4: list[Bar]) -> dict[str, Any]:
    """Confirm a swing reversal only after closed-H1 structure break and H1/H4 alignment.

    This is a transition guard for replacing an existing opposite SWING thesis;
    it never blocks ordinary signal creation and never enables execution.
    """
    direction = str(direction or "").upper()
    if direction not in ("BUY", "SELL") or len(h1) < 30 or len(h4) < 30:
        return {"watch": True, "confirmed": False, "reason": "INSUFFICIENT_CLOSED_H1_H4_HISTORY",
                "checks": {"h1_h4_aligned": False, "h1_structure_break": False},
                "method": "CLOSED_H1_STRUCTURE_BREAK_AND_H1_H4_TREND"}
    def trend_side(rows: list[Bar]) -> str:
        closes = [float(x.close) for x in rows]
        if len(closes) < 50:
            return "UNKNOWN"
        def ema(values: list[float], period: int) -> float:
            alpha = 2.0 / (period + 1.0)
            value = sum(values[:period]) / period
            for point in values[period:]:
                value = alpha * point + (1.0 - alpha) * value
            return value
        e20, e50 = ema(closes[-120:], 20), ema(closes[-200:], 50)
        if closes[-1] > e20 > e50:
            return "BUY"
        if closes[-1] < e20 < e50:
            return "SELL"
        return "NEUTRAL"
    h1_side, h4_side = trend_side(h1), trend_side(h4)
    previous = h1[-11:-1]
    last_close = float(h1[-1].close)
    if direction == "BUY":
        structure_break = bool(previous) and last_close > max(float(x.high) for x in previous)
    else:
        structure_break = bool(previous) and last_close < min(float(x.low) for x in previous)
    aligned = h1_side == direction and h4_side == direction
    confirmed = bool(aligned and structure_break)
    return {
        "watch": True, "confirmed": confirmed,
        "reason": "H1_H4_ALIGNED_AND_CLOSED_H1_STRUCTURE_BROKEN" if confirmed
                  else "REVERSAL_NOT_FULLY_CONFIRMED",
        "checks": {"h1_h4_aligned": aligned, "h1_structure_break": structure_break,
                   "h1_trend": h1_side, "h4_trend": h4_side},
        "method": "CLOSED_H1_STRUCTURE_BREAK_AND_H1_H4_TREND",
    }

def run_v3(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    if not isinstance(snapshot, dict):
        return {
            "engine_version": "v4.0",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "status": "WAIT", "reason": "داده بازار دریافت نشده است.",
            "symbols": {}, "execution_enabled": False,
        }

    quotes = snapshot.get("quotes") if isinstance(snapshot.get("quotes"), dict) else {}
    dxy = snapshot.get("dxy") if isinstance(snapshot.get("dxy"), dict) else {}
    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    dxy_ok, dxy_reason = validate_dxy_context(dxy, now_ms)
    dxy_trend = str(dxy.get("trend", "")).upper()
    # Positive means a weaker USD and an inverse supportive backdrop for the
    # two USD-quoted pairs. This is context only, never a veto.
    dxy_bias = (1.0 if dxy_trend == "SELL" else -1.0 if dxy_trend == "BUY" else 0.0) if dxy_ok else None
    out: dict[str, Any] = {}

    for symbol in SUPPORTED_SYMBOLS:
        q = quotes.get(symbol) if isinstance(quotes.get(symbol), dict) else {}
        try:
            bid, ask, qts = float(q["bid"]), float(q["ask"]), int(q["ts"])
            age = (now_ms - qts) / 1000.0
            if age < 0:
                bid, ask, age = 0.0, 0.0, 1e9
        except (KeyError, TypeError, ValueError, OverflowError):
            bid, ask, age = 0.0, 0.0, 1e9

        # News availability/release state is preserved for display, but missing
        # calendar coverage or an unconfirmed post-release reaction is not an
        # automatic blackout for this signal-only Quant product.
        news_ok, news_reason, news_state = evaluate_news_context(news, symbol, now_ms)
        bars = {tf: _bars(snapshot, symbol, tf, now_ms) for tf in TIMEFRAMES}
        market_dxy_bias = -dxy_bias if symbol == "USDJPY" and dxy_bias is not None else dxy_bias
        market = MarketSnapshot(
            symbol=symbol, bid=bid, ask=ask,
            m5=bars["M5"], m15=bars["M15"], h1=bars["H1"],
            h4=bars["H4"], d1=bars["D1"],
            dxy_bias=market_dxy_bias,
            news_risk=0.0,  # news is an advisory expert, not a hard signal filter
            data_age_seconds=age, source=str(q.get("source", "unknown")),
        )
        result = analyze(market)
        # Scalp exits adapt modestly to closed M5 candle range and ATR.
        # Nearby high-impact releases widen only the scalp volatility buffer.
        for signal in result.get("signals", []):
            _adaptive_scalp_levels(signal, bars["M5"], news, now_ms)
            if symbol == "USDJPY":
                for key in ("entry", "stop_loss"):
                    if signal.get(key) is not None:
                        signal[key] = round(float(signal[key]), 3)
                signal["take_profits"] = [
                    round(float(value), 3) for value in (signal.get("take_profits") or [])
                ]

        result["forward_math_research"] = analyze_multitimeframe_forward_math(
            bars["M5"], bars["M15"], bars["H1"]
        )
        news_context = build_news_signal_context(
            news, symbol, (snapshot.get("bars") or {}).get(symbol, {}), now_ms
        )
        unresolved_releases = unresolved_high_impact_news(news_context, symbol, now_ms, 60)
        recent_high_releases = [
            event for event in news_context.get("events", [])
            if event.get("impact") == "high"
            and isinstance(event.get("event_at_ms"), int)
            and 0 <= now_ms - event["event_at_ms"] <= 60 * 60_000
        ]
        post_release_checks = []
        for event in recent_high_releases:
            bias = event.get("pair_bias")
            reaction = event.get("reaction") or {}
            expected = "UP" if bias == "positive" else "DOWN" if bias == "negative" else None
            confirmed = bool(
                event.get("actual_forecast_available") is True
                and expected is not None
                and reaction.get("status") == "measured"
                and reaction.get("direction") == expected
            )
            post_release_checks.append({
                "event": event.get("name"), "confirmed": confirmed,
                "pair_bias": bias, "measured_reaction": reaction.get("direction"),
                "expected_reaction": expected,
            })

        if recent_high_releases or unresolved_releases:
            news_state = {
                **news_state,
                "status": "post_release_confirmed" if post_release_checks and all(x["confirmed"] for x in post_release_checks)
                          else "post_release_observation",
                "post_release_checks": post_release_checks,
                "unresolved_high_impact_events": unresolved_releases,
                "reason": "خبر پراثر منتشر شده اما نتیجه/واکنش کامل تأیید نشده است؛ وضعیت clear مجاز نیست.",
            }

        moe = enrich_fx_moe(market, result, snapshot, news_context)
        eu_gu_overlay = analyze_eu_gu_overlay(market, {**snapshot, "now_ms": now_ms}) if symbol in ("EURUSD", "GBPUSD") else None
        # Keep unvalidated pair-overlay candidates in a separate research
        # diagnostic. They must not enter the operational signal lifecycle
        # until OOS and after-cost economic gates are approved.
        usdjpy_motors = analyze_usdjpy(market, snapshot) if symbol == "USDJPY" else None
        if usdjpy_motors:
            result.setdefault("signals", []).extend(usdjpy_motors.get("signals", []))
        # Annotate every SWING candidate (baseline and MoE) with an explicit,
        # closed-candle reversal confirmation. The history tracker emits a
        # warning first and only replaces an opposite SWING after this is true.
        for swing_signal in result.get("signals", []):
            if str(swing_signal.get("cycle") or swing_signal.get("engine") or "").upper() == "SWING":
                existing_confirmation = swing_signal.get("reversal_confirmation") or {}
                computed_confirmation = _swing_reversal_confirmation(
                    str(swing_signal.get("direction") or ""), bars["H1"], bars["H4"]
                )
                if not bool(existing_confirmation.get("confirmed")):
                    swing_signal["reversal_confirmation"] = computed_confirmation
        result["news_research_context"] = news_context
        result["fx_moe"] = moe
        if eu_gu_overlay is not None:
            result["eu_gu_research_overlay"] = eu_gu_overlay
        if usdjpy_motors is not None:
            result["usd_jpy_engines"] = usdjpy_motors

        try:
            spread_pips = max(0.0, ask - bid) / (0.01 if symbol.endswith("JPY") else 0.0001) if bid > 0 and ask >= bid else None
        except (TypeError, ValueError):
            spread_pips = None
        signal_rows = result.get("signals", [])
        result["market_structure_shadow"] = analyze_market_structure_shadow(
            bars, signal_rows, q
        )
        result["signal_independence"] = classify_signal_clusters(signal_rows, spread_pips, pip_size=(0.01 if symbol.endswith("JPY") else 0.0001))
        for sig in signal_rows:
            # Apply one cycle-aligned observation horizon to baseline, MoE and USDJPY motors.
            cycle, cycle_timeout = _cycle_timeout_for_signal(sig)
            sig["cycle"] = cycle
            sig["expires_minutes"] = cycle_timeout
            # Give each independently generated source a stable motor marker
            # before corroboration/promotion is evaluated.
            sig.setdefault("motor_id", (
                "Q-MOE" if str(sig.get("source") or "").upper() == "QUANT_FX_MOE"
                else "CORE-" + cycle
            ))
            pip_size = 0.01 if symbol.endswith("JPY") else 0.0001
            structure_reviews = (result.get("market_structure_shadow") or {}).get("candidate_reviews") or []
            signal_entry = float(sig.get("entry") or 0.0)
            matched_structure = next((
                review for review in structure_reviews
                if isinstance(review, dict)
                and str(review.get("cycle") or "").upper() == str(sig.get("cycle") or "").upper()
                and str(review.get("direction") or "").upper() == str(sig.get("direction") or "").upper()
                and review.get("entry_price") is not None
                and abs(float(review["entry_price"]) - signal_entry)
                    <= max(abs(signal_entry) * 1e-8, pip_size * 0.1)
            ), None)
            _apply_market_structure_levels(
                sig, matched_structure,
                (spread_pips * pip_size) if spread_pips is not None else None,
                symbol,
            )
            sig["governance"] = assess_signal(
                sig, bars, news, symbol, now_ms, spread_pips,
                pip_size=pip_size
            )
            direction = sig.get("direction")
            dxy_aligned = None
            if dxy_ok and direction in ("BUY", "SELL") and market_dxy_bias:
                dxy_aligned = (direction == "BUY" and market_dxy_bias > 0) or (direction == "SELL" and market_dxy_bias < 0)
            sig["fundamental_context"] = {
                "dxy_trend": dxy_trend if dxy_ok else "UNKNOWN",
                "dxy_alignment": dxy_aligned,
                "calendar_status": news_state.get("status", "unknown"),
                "calendar_source": news.get("source") if isinstance(news, dict) else None,
                "recent_high_impact_release": bool(recent_high_releases),
                "post_release_confirmed": (
                    all(x["confirmed"] for x in post_release_checks) if post_release_checks else None
                ),
                "role": "context_only_not_a_trade_vote",
            }

        result["context"] = {
            "dxy_ready": dxy_ok, "dxy_reason": dxy_reason,
            "news_ready": news_ok, "news_reason": news_reason,
            "news_state": news_state,
            "news_pre_release_block_enabled": False,
            "post_release_confirmation_required": False,
            "post_release_checks": post_release_checks,
            "fundamental_context_ready": bool(dxy_ok and news_ok),
            "quote_age_seconds": round(age, 1),
            "price_source": q.get("source"),
            "news_policy": "ADVISORY_ONLY_NO_BLACKOUT",
            "dxy_policy": "ADVISORY_ONLY_NO_VETO",
        }
        # Regime routing and volatility context are applied before Meta-Controller
        # decisions so a regime mismatch becomes an auditable WATCHLIST reason,
        # never a silently deleted candidate.
        apply_regime_and_volatility(result, bars["H1"])
        # Enforce the USDJPY quarantine after all advisory overlays have run.
        if symbol == "USDJPY":
            for candidate in result.get("signals", []):
                # Final directional geometry normalization runs after all level
                # overlays, immediately before the USDJPY integrity/quarantine gate.
                _repair_usdjpy_directional_levels(candidate, symbol)
                _apply_pair_eligibility_guard(candidate, symbol, q, now_ms)
        out[symbol] = result

    # Quant-only diagnostics and signal overlays are added before the eight-core
    # read-only summary. No shared Elia Trade source file is modified.
    research_snapshot = dict(snapshot)
    research_snapshot["now_ms"] = now_ms
    eight_core_summary = attach_eight_core(
        out, research_snapshot,
        {"ready": dxy_ok, "trend": dxy_trend if dxy_ok else "UNKNOWN",
         "source": dxy.get("source") if dxy_ok else None, "reason": dxy_reason},
        {symbol: {
            "ready": bool((out.get(symbol, {}).get("context") or {}).get("news_ready")),
            "state": (out.get(symbol, {}).get("context") or {}).get("news_state", {}),
            "source": news.get("source"),
            "reason": (out.get(symbol, {}).get("context") or {}).get("news_reason"),
        } for symbol in SUPPORTED_SYMBOLS},
    )
    meta_governance = apply_meta_controller(out, snapshot, now_ms)
    portfolio_analysis = apply_correlation_and_trade_management(
        {"meta_governance": meta_governance, "symbols": out}, snapshot
    )
    meta_governance = portfolio_analysis.get("meta_governance", meta_governance)
    signals = sum(len(x.get("signals", [])) for x in out.values())
    return {
        "meta_governance": meta_governance,
        "portfolio_intelligence": portfolio_analysis.get("portfolio_intelligence", {}),
        "portfolio_correlation_matrix": portfolio_analysis.get("portfolio_correlation_matrix", {}),
        "engine_version": "v4.0",
        "ensemble_version": "elia-eight-core-v1",
        "quant_moe_version": "elia-quant-fx-moe-v1.2",
        "usd_jpy_engine_version": "elia-quant-usdjpy-v1.0",
        "eight_core": eight_core_summary,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "SIGNALS" if signals else "WAIT",
        "symbols": out,
        "summary": {"signals": signals, "waiting": max(0, 8 - signals)},
        "execution_enabled": False,
        "product_scope": list(SUPPORTED_SYMBOLS),
        "note": "ELIA QUANT مستقل: EUR/USD، GBP/USD و USD/JPY؛ USD/JPY شش موتور مستقل دارد و MoE وزن‌دار است، خبر و DXY فیلتر مسدودکننده نیستند و هیچ معامله‌ای اجرا نمی‌شود.",
    }
