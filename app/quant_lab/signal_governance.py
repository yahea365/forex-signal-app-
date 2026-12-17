"""Shadow-only risk governance diagnostics for ELIA QUANT.

These checks annotate research signals; they never execute orders or rewrite the
baseline signal direction. A later release may promote individual checks to
hard eligibility rules only after forward-demo validation.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any


def session_weight(now_ms: int) -> tuple[float, str]:
    """DST-aware London/New York session map; rollover follows 5pm New York."""
    utc_now = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
    london = utc_now.astimezone(ZoneInfo("Europe/London"))
    new_york = utc_now.astimezone(ZoneInfo("America/New_York"))
    ny_minute = new_york.hour * 60 + new_york.minute
    if 16 * 60 + 15 <= ny_minute < 17 * 60 + 15:
        return 0.0, "ROLLOVER"
    london_active = 8 <= london.hour < 17
    ny_active = 8 <= new_york.hour < 17
    if london_active and ny_active:
        return 1.0, "LONDON_NY_OVERLAP"
    if london_active:
        return 0.9, "LONDON"
    if ny_active:
        return 0.8, "NEW_YORK"
    if 0 <= utc_now.hour < 7:
        return 0.3, "ASIA"
    return 0.3, "OFF_PEAK"


def ewma_return_volatility(closes: list[float], lam: float = 0.94) -> float | None:
    """Return EWMA standard deviation of log returns (not EWMA absolute return)."""
    if len(closes) < 3 or not 0.0 < lam < 1.0:
        return None
    returns = []
    for left, right in zip(closes[:-1], closes[1:]):
        if left <= 0 or right <= 0 or not math.isfinite(left + right):
            continue
        returns.append(math.log(right / left))
    if len(returns) < 2:
        return None
    variance = returns[0] ** 2
    for value in returns[1:]:
        variance = lam * variance + (1.0 - lam) * value * value
    return math.sqrt(max(0.0, variance))


def _trend(rows: list[Any]) -> str:
    closes = [float(row.close) for row in rows if getattr(row, "close", None) is not None]
    if len(closes) < 55:
        return "UNKNOWN"
    def ema(values: list[float], period: int) -> float:
        alpha = 2.0 / (period + 1.0)
        value = sum(values[:period]) / period
        for item in values[period:]:
            value = alpha * item + (1.0 - alpha) * value
        return value
    fast, slow = ema(closes[-100:], 20), ema(closes[-100:], 50)
    if closes[-1] > fast > slow:
        return "BUY"
    if closes[-1] < fast < slow:
        return "SELL"
    return "NEUTRAL"


def mtf_confluence(bars: dict[str, list[Any]]) -> dict[str, Any]:
    weights = {"M5": 0.1, "M15": 0.2, "H1": 0.3, "H4": 0.4}
    sides = {tf: _trend(bars.get(tf, [])) for tf in weights}
    signed = {"BUY": 1.0, "SELL": -1.0, "NEUTRAL": 0.0}
    available = sum(weights[tf] for tf, side in sides.items() if side != "UNKNOWN")
    score = (sum(weights[tf] * signed[side] for tf, side in sides.items()
                 if side != "UNKNOWN") / available) if available else 0.0
    return {"score": round(score, 4), "timeframe_directions": sides,
            "available_weight": round(available, 4),
            "state": "INSUFFICIENT_DATA" if available < 0.6 else
                     "BULLISH" if score >= 0.5 else "BEARISH" if score <= -0.5 else "MIXED"}


def unresolved_high_impact_news(news: Any, symbol: str, now_ms: int,
                                window_minutes: int = 60) -> list[dict[str, Any]]:
    if not isinstance(news, dict) or not isinstance(news.get("events"), list):
        return []
    currencies = {"EURUSD": {"EUR", "USD"}, "GBPUSD": {"GBP", "USD"}, "USDJPY": {"USD", "JPY"}}.get(symbol, set())
    found = []
    for event in news["events"]:
        if not isinstance(event, dict) or str(event.get("impact", "")).lower() != "high":
            continue
        if str(event.get("currency", "")).upper() not in currencies:
            continue
        try:
            event_ms = int(event.get("event_at_ms") or event.get("timestamp_ms") or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        age = (now_ms - event_ms) / 60000 if event_ms else -1
        if 0 <= age <= window_minutes:
            actual_available = (event.get("actual_forecast_available") is True
                                or (event.get("actual") is not None and event.get("forecast") is not None))
            reaction = event.get("reaction") if isinstance(event.get("reaction"), dict) else {}
            resolved = actual_available and reaction.get("status") == "measured"
            if not resolved:
                found.append({"name": event.get("name", "High-impact release"),
                              "minutes_since_release": round(age, 1),
                              "actual_available": event.get("actual") is not None or event.get("actual_forecast_available") is True,
                              "forecast_available": event.get("forecast") is not None,
                              "reaction_status": reaction.get("status", "unavailable")})
    return found


def upcoming_high_impact_news(news: Any, symbol: str, now_ms: int,
                               window_minutes: int = 30) -> list[dict[str, Any]]:
    """Return upcoming pair-relevant high-impact events as risk context only."""
    if not isinstance(news, dict) or not isinstance(news.get("events"), list):
        return []
    currencies = {"EURUSD": {"EUR", "USD"}, "GBPUSD": {"GBP", "USD"},
                  "USDJPY": {"USD", "JPY"}}.get(str(symbol).upper(), set())
    country_currency = {"UNITED STATES": "USD", "US": "USD", "USA": "USD",
                        "EURO AREA": "EUR", "EUROZONE": "EUR", "EU": "EUR",
                        "UNITED KINGDOM": "GBP", "UK": "GBP",
                        "JAPAN": "JPY", "JP": "JPY"}
    found = []
    for event in news["events"]:
        if not isinstance(event, dict) or str(event.get("impact", "")).lower() != "high":
            continue
        raw_currency = str(event.get("currency") or event.get("country") or "").upper()
        currency = country_currency.get(raw_currency, raw_currency)
        if currency not in currencies:
            continue
        raw_time = event.get("event_at_ms") or event.get("timestamp_ms") or event.get("timestamp")
        try:
            if isinstance(raw_time, (int, float)) or str(raw_time).strip().replace(".", "", 1).isdigit():
                event_ms = int(float(raw_time))
                if abs(event_ms) < 100_000_000_000:
                    event_ms *= 1000
            else:
                parsed = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    continue
                event_ms = int(parsed.timestamp() * 1000)
        except (TypeError, ValueError, OverflowError):
            continue
        minutes = (event_ms - int(now_ms)) / 60000.0
        if 0 <= minutes <= max(0, int(window_minutes)):
            found.append({"name": event.get("name", "High-impact release"),
                          "currency": currency,
                          "minutes_until_release": round(minutes, 1)})
    return found


def _market_quality_snapshot(bars: dict[str, list[Any]], spread_pips: float | None,
                             pip_size: float, session: dict[str, Any],
                             spread_to_stop_risk: float | None) -> dict[str, Any]:
    m5 = list(bars.get("M5") or [])
    true_ranges = []
    previous_close = None
    for row in m5:
        try:
            high, low, close = float(row.high), float(row.low), float(row.close)
            if not all(math.isfinite(x) and x > 0 for x in (high, low, close)) or high < low:
                continue
            tr = max(high - low, abs(high - previous_close), abs(low - previous_close)) if previous_close else high - low
            true_ranges.append(tr)
            previous_close = close
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue
    atr = sum(true_ranges[-14:]) / min(14, len(true_ranges)) if true_ranges else None
    spread_price = spread_pips * pip_size if spread_pips is not None else None
    spread_to_atr = (spread_price / atr if spread_price is not None and atr and atr > 0 else None)
    volumes = []
    for row in m5:
        try:
            value = float(getattr(row, "volume", None))
            if math.isfinite(value) and value > 0:
                volumes.append(value)
        except (TypeError, ValueError, OverflowError):
            continue
    coverage = {tf: len(rows or []) for tf, rows in bars.items()}
    return {
        "spread_pips": round(spread_pips, 3) if spread_pips is not None else None,
        "m5_atr_pips": round(atr / pip_size, 3) if atr is not None and pip_size > 0 else None,
        "spread_to_m5_atr": round(spread_to_atr, 4) if spread_to_atr is not None else None,
        "spread_to_stop_risk": spread_to_stop_risk,
        "session": session,
        "closed_bar_coverage": coverage,
        "tick_volume_proxy": {
            "state": "AVAILABLE_TICK_VOLUME_PROXY" if len(volumes) >= 20 else "UNAVAILABLE_OR_INSUFFICIENT",
            "samples": len(volumes),
            "is_centralized_fx_volume": False,
        },
        "policy": "DIAGNOSTIC_ONLY_NO_SYNTHETIC_LIQUIDITY_NO_DIRECTIONAL_VETO",
    }


def assess_signal(signal: dict[str, Any], bars: dict[str, list[Any]],
                  news: Any, symbol: str, now_ms: int, spread_pips: float | None,
                  pip_size: float = 0.0001) -> dict[str, Any]:
    """Return transparent advisory diagnostics without modifying the signal."""
    cycle = str(signal.get("cycle") or signal.get("engine") or "").upper()
    direction = str(signal.get("direction") or "").upper()
    weight, session = session_weight(now_ms)
    confluence = mtf_confluence(bars)
    m5_closes = [float(x.close) for x in bars.get("M5", [])]
    m5_sigma = ewma_return_volatility(m5_closes)
    try:
        entry, stop = float(signal.get("entry")), float(signal.get("stop_loss"))
        risk_pips = abs(entry - stop) / pip_size
    except (TypeError, ValueError, ZeroDivisionError):
        risk_pips = None
    pending_news = unresolved_high_impact_news(news, symbol, now_ms)
    upcoming_news = upcoming_high_impact_news(news, symbol, now_ms)
    opposing = (direction == "BUY" and confluence["score"] <= -0.5) or (
        direction == "SELL" and confluence["score"] >= 0.5)
    warnings = []
    if cycle == "SCALP" and weight < 0.5:
        warnings.append("LOW_LIQUIDITY_SESSION")
    if pending_news:
        warnings.append("UNRESOLVED_HIGH_IMPACT_RELEASE")
    if upcoming_news:
        warnings.append("HIGH_IMPACT_NEWS_UPCOMING_REVIEW")
    if cycle == "SCALP" and opposing:
        warnings.append("STRONG_MTF_OPPOSITION")
    if cycle == "SCALP" and spread_pips is not None and risk_pips is not None and risk_pips > 0:
        if spread_pips / risk_pips >= 0.20:
            warnings.append("SPREAD_CONSUMES_RISK_BUDGET")
    uncertainty = signal.get("uncertainty")
    try:
        uncertainty = float(uncertainty) if uncertainty is not None else None
    except (TypeError, ValueError):
        uncertainty = None
    if uncertainty is not None and uncertainty > 0.60:
        warnings.append("HIGH_MODEL_UNCERTAINTY")
    spread_to_stop_risk = (round(spread_pips / risk_pips, 4)
                            if spread_pips is not None and risk_pips else None)
    session_context = {"name": session, "weight": weight,
                       "timezone": "Europe/London + America/New_York (DST-aware)"}
    market_quality = _market_quality_snapshot(
        bars, spread_pips, pip_size, session_context, spread_to_stop_risk
    )
    return {
        "version": "governance-shadow-v3",
        "mode": "SHADOW_ONLY",
        "market_quality": market_quality,
        "recommended_state": "WATCHLIST" if warnings else "REVIEW",
        "warnings": warnings,
        "session": session_context,
        "ewma": {"lambda": 0.94, "m5_log_return_sigma": m5_sigma,
                 "method": "EWMA_VARIANCE_OF_LOG_RETURNS"},
        "mtf_confluence": confluence,
        "spread_to_stop_risk": spread_to_stop_risk,
        "risk_distance_pips": round(risk_pips, 2) if risk_pips is not None else None,
        "unresolved_high_impact_events": pending_news,
        "upcoming_high_impact_events": upcoming_news,
        "execution_enabled": False,
    }


def classify_signal_clusters(signals: list[dict[str, Any]], spread_pips: float | None,
                             pip_size: float = 0.0001) -> dict[str, Any]:
    """Count independent theses, not each timeframe rendering as a new signal."""
    valid = []
    for item in signals:
        if not isinstance(item, dict) or item.get("direction") not in ("BUY", "SELL"):
            continue
        try:
            entry = float(item.get("entry"))
        except (TypeError, ValueError):
            continue
        valid.append((item, entry))
    clusters: list[dict[str, Any]] = []
    used: set[int] = set()
    tolerance = max((spread_pips or 0.0) * pip_size, 0.5 * pip_size) + pip_size * 1e-5
    for index, (item, entry) in enumerate(valid):
        if index in used:
            continue
        members = [(item, entry)]
        used.add(index)
        for other_index in range(index + 1, len(valid)):
            other, other_entry = valid[other_index]
            if other_index not in used and other.get("direction") == item.get("direction") and abs(other_entry - entry) <= tolerance + 1e-12:
                members.append((other, other_entry))
                used.add(other_index)
        cycles = sorted({str(member.get("cycle") or member.get("engine") or "UNKNOWN")
                         for member, _ in members})
        clusters.append({"direction": item.get("direction"), "entry_reference": entry,
                         "cycles": cycles, "rendered_signals": len(members),
                         "independent_thesis_count": 1})
    self_hedge = False
    for i, (left, left_entry) in enumerate(valid):
        for right, right_entry in valid[i + 1:]:
            if left.get("direction") != right.get("direction") and abs(left_entry-right_entry) <= tolerance + 1e-12:
                self_hedge = True
    return {"rendered_signal_count": len(valid), "independent_thesis_count": len(clusters),
            "self_hedge_within_spread": self_hedge, "entry_tolerance_pips": tolerance/pip_size,
            "clusters": clusters, "mode": "DIAGNOSTIC_ONLY"}
