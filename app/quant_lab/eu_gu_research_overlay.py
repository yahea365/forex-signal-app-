"""Pair-specific research overlay transferring validated design patterns, not USDJPY parameters.

Adds independent Breakout, Momentum, Session Breakout and optional Carry diagnostics
for EURUSD/GBPUSD. Outputs are research candidates only; no order execution.
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from statistics import mean
from typing import Any, Sequence
from zoneinfo import ZoneInfo

PAIR_CONFIG = {
    "EURUSD": {"pip_size": 0.0001, "decimals": 5, "activation": 0.24,
               "rate_formula": "ECB_MINUS_FED", "session_zones": ("Europe/London", "America/New_York")},
    "GBPUSD": {"pip_size": 0.0001, "decimals": 5, "activation": 0.26,
               "rate_formula": "BOE_MINUS_FED", "session_zones": ("Europe/London", "America/New_York")},
}
MODEL_VERSION = "elia-quant-eu-gu-overlay-v1.0"


def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _timestamp_ms(value: Any) -> int | None:
    number = _number(value)
    if number is None or number <= 0:
        return None
    stamp = int(number)
    return stamp * 1000 if stamp < 100_000_000_000 else stamp


def _clean_bars(rows: Sequence[Any], interval_ms: int | None = None) -> tuple[list[Any], dict[str, int]]:
    valid = []
    invalid = duplicate = 0
    for row in rows or ():
        stamp = _timestamp_ms(getattr(row, "time", None))
        values = [_number(getattr(row, key, None)) for key in ("open", "high", "low", "close")]
        if stamp is None or any(value is None or value <= 0 for value in values):
            invalid += 1
            continue
        op, high, low, close = values
        if not (low <= min(op, close) <= max(op, close) <= high):
            invalid += 1
            continue
        valid.append((stamp, row))
    valid.sort(key=lambda item: item[0])
    deduped = []
    seen = set()
    for stamp, row in valid:
        if stamp in seen:
            duplicate += 1
            continue
        seen.add(stamp)
        deduped.append(row)
    suspicious_gaps = 0
    if interval_ms:
        stamps = [_timestamp_ms(getattr(row, "time", None)) for row in deduped]
        suspicious_gaps = sum(1 for left, right in zip(stamps, stamps[1:])
                              if left and right and 1.5 * interval_ms < right - left < 12 * interval_ms)
    return deduped, {"invalid_rows": invalid, "duplicate_timestamps": duplicate,
                     "suspicious_gaps": suspicious_gaps}


def _has_recent_gap(rows: Sequence[Any], interval_ms: int, lookback: int) -> bool:
    recent = rows[-lookback:]
    stamps = [_timestamp_ms(getattr(row, "time", None)) for row in recent]
    return any(left and right and 1.5 * interval_ms < right - left < 12 * interval_ms
               for left, right in zip(stamps, stamps[1:]))


def _atr(rows: Sequence[Any], period: int = 14) -> float:
    if len(rows) < period + 1:
        return 0.0
    true_ranges = []
    for previous, current in zip(rows[-period-1:-1], rows[-period:]):
        high, low = float(current.high), float(current.low)
        prev_close = float(previous.close)
        true_ranges.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    value = mean(true_ranges) if true_ranges else 0.0
    return value if isfinite(value) and value > 0 else 0.0


def _session_range(rows: Sequence[Any], now_ms: int, zones: Sequence[str]) -> dict[str, Any]:
    """Build a DST-aware London, New York, or true overlap range from closed M15 bars."""
    now = datetime.fromtimestamp(now_ms / 1000, timezone.utc)
    active_windows = []
    for zone_name in zones:
        zone = ZoneInfo(zone_name)
        local_now = now.astimezone(zone)
        session_date = local_now.date()
        start_local = datetime(session_date.year, session_date.month, session_date.day, 8, 0, tzinfo=zone)
        end_local = datetime(session_date.year, session_date.month, session_date.day, 17, 0, tzinfo=zone)
        start_ms = int(start_local.timestamp() * 1000)
        end_ms = int(end_local.timestamp() * 1000)
        if start_ms <= now_ms < end_ms:
            active_windows.append((zone_name, start_ms, end_ms))
    if not active_windows:
        return {"available": False, "reason": "OUTSIDE_DEFINED_LONDON_NY_SESSIONS"}
    if len(active_windows) > 1:
        start_ms = max(item[1] for item in active_windows)
        end_ms = min(item[2] for item in active_windows)
        session_name = "LONDON_NEW_YORK_OVERLAP"
        timezone_name = "UTC"
    else:
        session_name, start_ms, end_ms = active_windows[0]
        timezone_name = session_name
    selected = []
    for bar in rows:
        stamp = _timestamp_ms(getattr(bar, "time", None))
        if stamp is None or stamp < start_ms or stamp + 15 * 60_000 > min(now_ms, end_ms):
            continue
        selected.append(bar)
    if len(selected) < 9:
        return {"available": False, "reason": "INSUFFICIENT_CLOSED_SESSION_M15",
                "session": session_name, "bars": len(selected)}
    # The latest fully closed M15 candle is the trigger; it is excluded from its own range.
    prior = selected[:-1]
    if len(prior) < 8:
        return {"available": False, "reason": "INSUFFICIENT_PRIOR_SESSION_RANGE",
                "session": session_name}
    stamps = [_timestamp_ms(getattr(bar, "time", None)) for bar in selected]
    if any(left and right and right - left > 22.5 * 60_000
           for left, right in zip(stamps, stamps[1:])):
        return {"available": False, "reason": "SESSION_DATA_GAP_DETECTED",
                "session": session_name, "bars": len(selected)}
    return {"available": True, "session": session_name, "timezone": timezone_name,
            "active_sessions": [item[0] for item in active_windows],
            "window_start_ms": start_ms, "window_end_ms": end_ms,
            "high": max(float(bar.high) for bar in prior),
            "low": min(float(bar.low) for bar in prior), "bars": len(prior),
            "source": "CLOSED_M15_LOCAL_SESSION_OR_OVERLAP_RANGE",
            "trigger_timestamp_ms": _timestamp_ms(getattr(selected[-1], "time", None))}


def _carry(snapshot: dict[str, Any], symbol: str, now_ms: int, expected_formula: str) -> dict[str, Any]:
    rates = snapshot.get("rate_differentials")
    item = rates.get(symbol) if isinstance(rates, dict) else None
    if not isinstance(item, dict):
        return {"available": False, "score": None, "reason": "VALIDATED_PAIR_RATE_DIFFERENTIAL_UNAVAILABLE"}
    differential = _number(item.get("annualized_pct"))
    stamp = _timestamp_ms(item.get("ts"))
    fresh = bool(stamp and 0 <= now_ms - stamp <= 24 * 60 * 60_000)
    if (differential is None or item.get("status") != "VALIDATED"
            or item.get("formula") != expected_formula or not item.get("source") or not fresh):
        return {"available": False, "score": None, "reason": "VALIDATED_PAIR_RATE_DIFFERENTIAL_UNAVAILABLE"}
    # Differential is base-currency policy rate minus USD policy rate.
    score = max(-0.35, min(0.35, differential / 5.0))
    return {"available": True, "score": round(score, 4),
            "reason": "VALIDATED_BASE_MINUS_USD_RATE_DIFFERENTIAL",
            "source": item.get("source"), "annualized_pct": differential,
            "formula": expected_formula}


def _risk_signal(symbol: str, motor: str, score: float, bars: Sequence[Any],
                 quote: float, direction: str, cycle: str, config: dict[str, Any],
                 reason: str) -> dict[str, Any] | None:
    atr = _atr(bars)
    if atr <= 0 or quote <= 0:
        return None
    sign = 1 if direction == "BUY" else -1
    stop_distance = max(1.5 * atr, 3 * config["pip_size"])
    target_distance = max(1.35 * stop_distance, 4 * config["pip_size"])
    entry = round(quote, config["decimals"])
    stop = round(entry - sign * stop_distance, config["decimals"])
    targets = [round(entry + sign * target_distance * factor, config["decimals"])
               for factor in (1.0, 1.7, 2.4)]
    if not (stop < entry < targets[0] if sign > 0 else targets[0] < entry < stop):
        return None
    return {
        "symbol": symbol, "engine": motor, "cycle": cycle, "motor_id": f"{symbol}-{motor}",
        "direction": direction, "entry": entry, "stop_loss": stop, "take_profits": targets,
        "expires_minutes": 5 * 24 * 60 if cycle == "MULTI_DAY" else 1440 if cycle == "SWING" else 240,
        "score": round(2 + 3 * abs(score), 2),
        "confidence_label": "امتیاز پژوهشی مستقل؛ احتمال برد کالیبره‌شده نیست",
        "research_score": round(score, 4), "status": "RESEARCH_ONLY",
        "operational_eligibility": "NOT_APPROVED_PENDING_OOS_AND_ECONOMIC_VALIDATION",
        "source": "FX_PAIR_RESEARCH_OVERLAY", "model_version": MODEL_VERSION,
        "pip_size": config["pip_size"], "price_decimals": config["decimals"],
        "cost_pips": None, "rationale": [reason, "پارامترها مختص جفت‌ارز؛ اعتبار اقتصادی هنوز اثبات نشده"],
        "risk_model": {"atr": round(atr, 8), "stop_distance": round(stop_distance, 8),
                       "target_distance": round(target_distance, 8),
                       "basis": "RESEARCH_ATR_FALLBACK_NOT_VALIDATED"},
        "execution_enabled": False,
    }


def analyze_eu_gu_overlay(market: Any, snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    symbol = str(getattr(market, "symbol", "")).upper().replace("/", "")
    config = PAIR_CONFIG.get(symbol)
    if config is None:
        return {"state": "UNSUPPORTED_SYMBOL", "symbol": symbol, "motors": {}, "signals": [],
                "execution_enabled": False}
    bid, ask = _number(getattr(market, "bid", None)), _number(getattr(market, "ask", None))
    age = _number(getattr(market, "data_age_seconds", None))
    if bid is None or ask is None or bid <= 0 or ask <= bid or age is None or age < 0 or age > 90:
        return {"state": "WAIT", "reason": "FRESH_VALID_BID_ASK_REQUIRED", "motors": {},
                "signals": [], "execution_enabled": False}

    h1, h1_quality = _clean_bars(getattr(market, "h1", ()), 60 * 60_000)
    m15, m15_quality = _clean_bars(getattr(market, "m15", ()), 15 * 60_000)
    d1, d1_quality = _clean_bars(getattr(market, "d1", ()), 24 * 60 * 60_000)
    motors: dict[str, dict[str, Any]] = {}

    # Breakout: completed H1 close beyond the preceding 20 completed-bar range.
    if len(h1) >= 21 and not _has_recent_gap(h1, 60 * 60_000, 21):
        prior, last = h1[-21:-1], h1[-1]
        close = float(last.close)
        high = max(float(row.high) for row in prior)
        low = min(float(row.low) for row in prior)
        score = 0.8 if close > high else -0.8 if close < low else 0.0
        motors["BREAKOUT"] = {"available": score != 0, "score": score,
                              "reason": "CLOSED_H1_20_BAR_RANGE",
                              "prior_high": high, "prior_low": low}
    else:
        motors["BREAKOUT"] = {"available": False, "score": None,
                              "reason": "RECENT_H1_GAP_OR_HISTORY_INSUFFICIENT"}

    # Momentum: require a real positive ATR on BOTH timeframes; no epsilon fallback.
    atr_h1, atr_m15 = _atr(h1), _atr(m15)
    if (len(h1) >= 15 and len(m15) >= 15 and atr_h1 > 0 and atr_m15 > 0
            and not _has_recent_gap(h1, 60 * 60_000, 5)
            and not _has_recent_gap(m15, 15 * 60_000, 9)):
        h1_move = (float(h1[-1].close) - float(h1[-5].close)) / (2 * atr_h1)
        m15_move = (float(m15[-1].close) - float(m15[-9].close)) / (2 * atr_m15)
        score = max(-1.0, min(1.0, 0.45 * h1_move + 0.55 * m15_move))
        motors["MOMENTUM"] = {"available": True, "score": round(score, 4),
                              "reason": "M15_H1_ATR_NORMALIZED_MOMENTUM",
                              "atr_h1": atr_h1, "atr_m15": atr_m15}
    else:
        motors["MOMENTUM"] = {"available": False, "score": None,
                              "reason": "BOTH_TIMEFRAME_ATR_HISTORY_REQUIRED"}

    now_ms = _number(snapshot.get("now_ms"))
    session = _session_range(m15, int(now_ms), config["session_zones"]) if now_ms else {
        "available": False, "reason": "UTC_REFERENCE_TIME_UNAVAILABLE"}
    latest_m15_ts = _timestamp_ms(getattr(m15[-1], "time", None)) if m15 else None
    if session.get("available") and m15 and latest_m15_ts == session.get("trigger_timestamp_ms"):
        close = float(m15[-1].close)
        score = 0.75 if close > session["high"] else -0.75 if close < session["low"] else 0.0
        motors["SESSION_BREAKOUT"] = {"available": score != 0, "score": score,
                                      "reason": "CLOSED_LOCAL_SESSION_RANGE",
                                      "session": session}
    elif session.get("available"):
        motors["SESSION_BREAKOUT"] = {"available": False, "score": None,
                                      "reason": "LATEST_CLOSED_BAR_NOT_IN_ACTIVE_SESSION",
                                      "session": session}
    else:
        motors["SESSION_BREAKOUT"] = {"available": False, "score": None,
                                      "reason": session.get("reason", "SESSION_RANGE_UNAVAILABLE"),
                                      "session": session}

    carry = _carry(snapshot, symbol, int(now_ms), config["rate_formula"]) if now_ms else {
        "available": False, "score": None, "reason": "UTC_REFERENCE_TIME_UNAVAILABLE"}
    carry["directional_signal_eligible"] = False
    carry["role"] = "NON_DIRECTIONAL_MACRO_CONTEXT_ONLY"
    motors["CARRY"] = carry

    signals = []
    for motor, item in motors.items():
        # A rate differential is a financing/fundamental context, not a standalone
        # directional spot-price forecast. Keep it out of BUY/SELL candidates.
        if motor == "CARRY":
            continue
        if not item.get("available") or item.get("score") is None:
            continue
        score = float(item["score"])
        if abs(score) < config["activation"]:
            continue
        direction = "BUY" if score > 0 else "SELL"
        source_bars = (d1 if motor == "CARRY"
                       else h1 if motor == "BREAKOUT" else m15)
        cycle = "MULTI_DAY" if motor == "CARRY" else "SWING" if motor == "BREAKOUT" else "SCALP"
        quote = ask if direction == "BUY" else bid
        signal = _risk_signal(symbol, motor, score, source_bars, quote, direction,
                              cycle, config, str(item.get("reason", motor)))
        if signal:
            signal["cost_pips"] = round((ask - bid) / config["pip_size"], 3)
            signals.append(signal)

    return {
        "state": "READY" if len(h1) >= 21 and len(m15) >= 15 else "PARTIAL",
        "symbol": symbol, "model_version": MODEL_VERSION,
        "pair_config": {"pip_size": config["pip_size"], "decimals": config["decimals"],
                        "activation_threshold": config["activation"],
                        "threshold_status": "EXPLORATORY_NOT_OOS_OPTIMIZED"},
        "motors": motors, "signals": signals,
        "history": {"H1": len(h1), "M15": len(m15)},
        "data_quality": {"H1": h1_quality, "M15": m15_quality, "D1": d1_quality},
        "carry_policy": "ECB_MINUS_FED_FOR_EURUSD; BOE_MINUS_FED_FOR_GBPUSD; unavailable unless source and freshness validated",
        "execution_enabled": False,
    }
