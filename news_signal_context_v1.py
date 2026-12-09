"""Verified economic event context for the FX signal engines.

This module exposes timestamp-valid Actual/Forecast/Previous values, explicit
event-specific currency semantics, and the first complete post-release M5
reaction. The adapter may use the verified context to weight a technical
setup, but this module never creates a trade entry by itself.
"""
from __future__ import annotations

import math
from typing import Any

PAIR_CURRENCIES = {
    "EURUSD": {"EUR": 1, "USD": -1},
    "GBPUSD": {"GBP": 1, "USD": -1},
}
PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001}
M5_MS = 5 * 60_000
VALID_BIASES = {"positive", "negative", "neutral"}


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _closed_m5_reaction(bars: Any, event_at_ms: int, now_ms: int, pip_size: float) -> dict[str, Any]:
    """Measure first fully closed M5 bar after event against last close pre-event."""
    if not isinstance(bars, list):
        return {"status": "unavailable", "reason": "داده M5 موجود نیست"}
    valid: list[tuple[int, float]] = []
    for row in bars:
        if not isinstance(row, dict) or row.get("complete") is not True:
            continue
        ts = row.get("ts", row.get("timestamp"))
        close = _finite_number(row.get("close"))
        if (isinstance(ts, int) and not isinstance(ts, bool) and close is not None
                and close > 0 and ts + M5_MS <= now_ms):
            valid.append((ts, close))
    valid.sort(key=lambda item: item[0])
    before = [item for item in valid if item[0] + M5_MS <= event_at_ms]
    # Include the M5 candle that contains the release timestamp; its close
    # is the first fully observed reaction after the event.
    after = [item for item in valid if item[0] + M5_MS > event_at_ms]
    if not before or not after:
        return {"status": "unavailable", "reason": "کندل بسته قبل و بعد از انتشار کافی نیست"}
    baseline = before[-1][1]
    observed_at, observed = after[0]
    change = (observed - baseline) / pip_size
    return {
        "status": "measured",
        "direction": "UP" if change > 0 else "DOWN" if change < 0 else "FLAT",
        "change_pips": round(change, 2),
        "baseline_close": baseline,
        "observed_close": observed,
        "observed_candle_open_ms": observed_at,
        "method": "first fully closed M5 close after event vs last fully closed M5 close before event",
    }


def _infer_currency_bias(event: dict[str, Any], actual: float | None,
                         forecast: float | None) -> tuple[str, str]:
    """Conservative event semantics; unknown indicators remain unclassified."""
    if actual is None or forecast is None:
        return "unavailable", "unavailable"
    name = str(event.get("name") or "").lower()
    # Higher values generally support near-term rate expectations for these
    # releases; unemployment/claims are inverse. This is a semantic prior,
    # never the final effect shown to users (M5 price reaction must confirm it).
    higher_supports = (
        "cpi", "consumer price", "inflation", "pce", "ppi", "producer price",
        "gdp", "gross domestic", "retail sales", "nonfarm", "non-farm",
        "employment change", "payroll", "average hourly earnings", "wage",
        "pmi", "ism manufacturing", "ism services", "industrial production",
        "interest rate", "policy rate", "cash rate",
    )
    higher_weakens = (
        "unemployment rate", "jobless claims", "initial claims",
        "continuing claims", "unemployment claims",
    )
    if any(token in name for token in higher_weakens):
        higher_sign = -1
        semantic = "inverse_labour_indicator"
    elif any(token in name for token in higher_supports):
        higher_sign = 1
        semantic = "higher_is_rate_supportive"
    else:
        return "unavailable", "unmapped_indicator"
    delta = actual - forecast
    if abs(delta) <= max(1e-12, abs(forecast) * 1e-9):
        return "neutral", semantic
    currency_bias = "positive" if delta * higher_sign > 0 else "negative"
    return currency_bias, semantic


def build_news_signal_context(news: Any, pair: str, bars_by_timeframe: Any, now_ms: int) -> dict[str, Any]:
    """Return a compact, non-decisional event overlay for the signal response."""
    base = {
        "state": "VERIFIED_CONTEXT",
        "affects_signal_score": True,
        "creates_trade_direction": False,
        "pair": pair,
        "events": [],
        "note": "اثر خبر فقط پس از اعتبارسنجی Actual/Forecast، معنای اقتصادی رویداد و اولین کندل کامل M5 می‌تواند زمینه و امتیاز ستاپ فنی را تقویت یا تضعیف کند؛ به‌تنهایی سیگنال نمی‌سازد.",
    }
    if pair not in PAIR_CURRENCIES or not isinstance(news, dict):
        base["state"] = "UNAVAILABLE"
        base["reason"] = "ساختار خبر یا جفت‌ارز معتبر نیست"
        return base
    rows = news.get("events")
    if not isinstance(rows, list):
        base["state"] = "UNAVAILABLE"
        base["reason"] = "فهرست رویدادها موجود نیست"
        return base

    m5 = bars_by_timeframe.get("M5", []) if isinstance(bars_by_timeframe, dict) else []
    summaries = []
    for event in rows[:50]:
        if not isinstance(event, dict):
            continue
        currency = event.get("currency")
        if currency not in PAIR_CURRENCIES[pair]:
            continue
        event_at = event.get("event_at_ms")
        if not isinstance(event_at, int) or isinstance(event_at, bool) or event_at > now_ms:
            continue
        actual = _finite_number(event.get("actual"))
        forecast = _finite_number(event.get("forecast"))
        previous = _finite_number(event.get("previous"))
        released_at = event.get("actual_published_at_ms", event.get("released_at_ms"))
        actual_valid = (actual is not None and forecast is not None
                        and isinstance(released_at, int) and not isinstance(released_at, bool)
                        and event_at <= released_at <= now_ms)
        bias = str(event.get("currency_bias", "")).strip().lower()
        bias_source = "provider_explicit"
        semantic = "provider_explicit"
        if bias not in VALID_BIASES:
            bias, semantic = _infer_currency_bias(event, actual if actual_valid else None,
                                                   forecast if actual_valid else None)
            bias_source = "event_semantics" if bias in VALID_BIASES else "unavailable"
        pair_bias = "unavailable"
        if bias in VALID_BIASES:
            pair_bias = bias
            if PAIR_CURRENCIES[pair][currency] < 0 and pair_bias in ("positive", "negative"):
                pair_bias = "negative" if pair_bias == "positive" else "positive"

        reaction_anchor = released_at if actual_valid else event_at
        summaries.append({
            "name": str(event.get("name") or "رویداد اقتصادی")[:120],
            "currency": currency,
            "impact": event.get("impact") if event.get("impact") in ("high", "medium", "low") else "unknown",
            "event_at_ms": event_at,
            "actual_published_at_ms": released_at if actual_valid else None,
            "actual_forecast_available": actual_valid,
            "raw_surprise": round(actual - forecast, 8) if actual_valid else None,
            "previous": previous,
            "currency_bias": bias,
            "currency_bias_source": bias_source,
            "economic_semantics": semantic,
            "pair_bias": pair_bias,
            "reaction": _closed_m5_reaction(m5, reaction_anchor, now_ms, PIP_SIZE[pair]),
        })
    base["events"] = summaries
    base["state"] = "AVAILABLE" if summaries else "NO_RELEASED_EVENTS"
    return base
