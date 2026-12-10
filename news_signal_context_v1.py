"""Economic-news event intelligence for ELIA QUANT (advisory; never a trade veto).

Consumes only timestamped events supplied by the configured calendar provider. It
never fabricates missing calendar data or infers economic semantics from a raw
numeric surprise. It emits upcoming reminder milestones and measured post-release
price reactions so the UI/notification layer can present them independently.
"""
from __future__ import annotations

import math
from typing import Any

PAIR_CURRENCIES = {
    "EURUSD": {"EUR": 1, "USD": -1},
    "GBPUSD": {"GBP": 1, "USD": -1},
    "USDJPY": {"USD": 1, "JPY": -1},
}
PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}
M5_MS = 5 * 60_000
ALERT_MILESTONES_MS = (
    ("8h", 8 * 60 * 60_000),
    ("1h", 60 * 60_000),
    ("30m", 30 * 60_000),
    ("5m", 5 * 60_000),
    ("2m", 2 * 60_000),
)
VALID_BIASES = {"positive", "negative", "neutral"}


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _valid_closed_m5(bars: Any, now_ms: int) -> list[tuple[int, float]]:
    valid = []
    if not isinstance(bars, list):
        return valid
    for row in bars:
        if not isinstance(row, dict):
            continue
        ts = row.get("ts", row.get("timestamp"))
        close = _finite_number(row.get("close"))
        if (isinstance(ts, int) and not isinstance(ts, bool) and close is not None
                and close > 0 and row.get("complete") is True and ts + M5_MS <= now_ms):
            valid.append((ts, close))
    return sorted(set(valid))


def _reaction(bars: list[tuple[int, float]], event_at_ms: int,
              now_ms: int, window_minutes: int, pip_size: float) -> dict[str, Any]:
    """Compare first fully closed M5 close at/after the requested horizon to pre-event close."""
    if not bars:
        return {"status": "unavailable", "reason": "داده M5 بسته‌شده موجود نیست"}
    baseline = [close for ts, close in bars if ts + M5_MS <= event_at_ms]
    horizon = event_at_ms + window_minutes * 60_000
    after = [(ts, close) for ts, close in bars if ts >= event_at_ms and ts + M5_MS >= horizon]
    if not baseline or not after or now_ms < horizon:
        return {"status": "pending" if now_ms < horizon else "unavailable",
                "reason": "برای تکمیل بازه واکنش، کندل بسته‌شده کافی نیست"}
    ts, close = after[0]
    change = (close - baseline[-1]) / pip_size
    return {
        "status": "measured",
        "direction": "UP" if change > 0 else "DOWN" if change < 0 else "FLAT",
        "change_pips": round(change, 2),
        "baseline_close": baseline[-1],
        "observed_close": close,
        "observed_candle_open_ms": ts,
        "window_minutes": window_minutes,
        "method": "closed M5 price vs last closed pre-release M5 price",
    }


def build_news_signal_context(news: Any, pair: str, bars_by_timeframe: Any,
                              now_ms: int) -> dict[str, Any]:
    """Build upcoming reminders and measured release-reaction diagnostics for one pair."""
    base = {
        "state": "SHADOW_ONLY",
        "affects_signal_score": False,
        "creates_trade_direction": False,
        "blocks_signals": False,
        "pair": pair,
        "display_timezone": "Asia/Tehran",
        "alert_milestones": [name for name, _ in ALERT_MILESTONES_MS],
        "events": [],
        "upcoming_alerts": [],
        "note": "خبر و DXY زمینه تحلیلی‌اند؛ نبود تقویم یا نزدیک‌بودن خبر به‌تنهایی سیگنال را مسدود نمی‌کند.",
    }
    if pair not in PAIR_CURRENCIES or not isinstance(news, dict):
        base.update({"state": "UNAVAILABLE", "reason": "ساختار خبر یا جفت‌ارز معتبر نیست"})
        return base
    rows = news.get("events")
    if not isinstance(rows, list):
        base.update({"state": "UNAVAILABLE", "reason": "فهرست رویدادهای تقویم موجود نیست"})
        return base

    m5 = _valid_closed_m5(
        (bars_by_timeframe.get("M5", []) if isinstance(bars_by_timeframe, dict) else []),
        now_ms,
    )
    summaries, reminders = [], []
    for event in rows[:200]:
        if not isinstance(event, dict):
            continue
        currency = str(event.get("currency") or "").upper()
        if currency not in PAIR_CURRENCIES[pair]:
            continue
        event_at = event.get("event_at_ms")
        if not isinstance(event_at, int) or isinstance(event_at, bool) or event_at <= 0:
            continue
        impact = str(event.get("impact") or "unknown").lower()
        if impact not in ("high", "medium", "low"):
            impact = "unknown"
        name = str(event.get("name") or "رویداد اقتصادی")[:120]
        minutes_to_event = (event_at - now_ms) / 60_000
        milestones_due = []
        if event_at > now_ms:
            remaining = event_at - now_ms
            for index, (label, lead_ms) in enumerate(ALERT_MILESTONES_MS):
                lower_bound = ALERT_MILESTONES_MS[index + 1][1] if index + 1 < len(ALERT_MILESTONES_MS) else 0
                if lower_bound < remaining <= lead_ms:
                    milestones_due.append(label)
                    reminders.append({
                        "event": name, "currency": currency, "impact": impact,
                        "event_at_ms": event_at, "minutes_to_event": round(minutes_to_event, 1),
                        "milestone": label, "timezone": "Asia/Tehran",
                        "notification_recommended": True,
                    })
        actual = _finite_number(event.get("actual"))
        forecast = _finite_number(event.get("forecast"))
        previous = _finite_number(event.get("previous"))
        released_at = event.get("actual_published_at_ms", event.get("released_at_ms"))
        actual_valid = (actual is not None and forecast is not None
                        and isinstance(released_at, int) and not isinstance(released_at, bool)
                        and event_at <= released_at <= now_ms)
        bias = str(event.get("currency_bias", "")).strip().lower()
        if bias not in VALID_BIASES:
            bias = "unavailable"
        pair_bias = bias
        if bias in ("positive", "negative") and PAIR_CURRENCIES[pair][currency] < 0:
            pair_bias = "negative" if bias == "positive" else "positive"
        reactions = {}
        if event_at <= now_ms:
            for horizon in (5, 15, 30):
                reactions[f"{horizon}m"] = _reaction(
                    m5, event_at, now_ms, horizon, PIP_SIZE[pair]
                )
        summaries.append({
            "name": name, "currency": currency, "impact": impact,
            "event_at_ms": event_at, "minutes_to_event": round(minutes_to_event, 1),
            "milestones_due": milestones_due,
            "actual_forecast_available": actual_valid,
            "actual": actual if actual_valid else None,
            "forecast": forecast if actual_valid else None,
            "previous": previous,
            "raw_surprise": round(actual - forecast, 8) if actual_valid else None,
            "currency_bias": bias, "pair_bias": pair_bias,
            "reactions": reactions,
            "reaction": reactions.get("5m", {"status": "scheduled" if event_at > now_ms else "unavailable"}),
        })
    base["events"] = sorted(summaries, key=lambda x: x["event_at_ms"])
    base["upcoming_alerts"] = sorted(reminders, key=lambda x: x["event_at_ms"])
    base["state"] = "AVAILABLE" if summaries else "NO_RELEVANT_EVENTS"
    base["calendar_source"] = news.get("source")
    base["calendar_timestamp_ms"] = news.get("timestamp_ms")
    return base
