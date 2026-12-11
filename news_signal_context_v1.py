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



def _valid_closed_m5_ohlc(bars: Any, now_ms: int) -> list[dict[str, float | int]]:
    valid = []
    if not isinstance(bars, list):
        return valid
    for row in bars:
        if not isinstance(row, dict):
            continue
        ts = row.get("ts", row.get("timestamp"))
        values = [_finite_number(row.get(key)) for key in ("open", "high", "low", "close")]
        if (not isinstance(ts, int) or isinstance(ts, bool) or any(v is None or v <= 0 for v in values)
                or row.get("complete") is not True or ts + M5_MS > now_ms):
            continue
        op, high, low, close = values
        if high < max(op, close, low) or low > min(op, close, high):
            continue
        valid.append({"ts": ts, "open": op, "high": high, "low": low, "close": close})
    return sorted(valid, key=lambda x: x["ts"])


def _pre_news_bias(rows: list[dict[str, float | int]], event_at_ms: int) -> dict[str, Any]:
    cutoff = event_at_ms - 60 * 60_000
    selected = [x for x in rows if cutoff <= int(x["ts"]) < event_at_ms]
    if len(selected) < 6:
        return {"state": "INSUFFICIENT", "bias_direction": 0, "confidence": 0.0}
    closes = [float(x["close"]) for x in selected]
    ranges = [float(x["high"]) - float(x["low"]) for x in selected]
    avg_range = sum(ranges) / len(ranges)
    recent_range = sum(ranges[-6:]) / 6.0
    compression = recent_range / max(avg_range, 1e-12)
    weights = [math.exp(-2.5 * (len(closes) - i - 2) / max(len(closes) - 1, 2))
               for i in range(len(closes) - 1)]
    changes = [closes[i + 1] - closes[i] for i in range(len(closes) - 1)]
    drift = sum(w * d for w, d in zip(weights, changes)) / max(sum(weights), 1e-12)
    drift_strength = abs(drift) / max(avg_range, 1e-12)
    up_wick = sum(max(0.0, float(x["high"]) - max(float(x["open"]), float(x["close"])))
                  for x in selected[-6:])
    down_wick = sum(max(0.0, min(float(x["open"]), float(x["close"])) - float(x["low"]))
                    for x in selected[-6:])
    wick = (up_wick - down_wick) / max(up_wick + down_wick, 1e-12)
    confidence = min(1.0, 0.45 * min(drift_strength * 3.0, 1.0)
                     + 0.30 * abs(wick) + 0.25 * max(0.0, 1.0 - compression))
    return {"state": "READY", "bias_direction": 1 if drift > 0 else -1 if drift < 0 else 0,
            "confidence": round(confidence, 3), "drift_atr_ratio": round(drift_strength, 3),
            "volatility_compression": round(compression, 3), "wick_asymmetry": round(wick, 3),
            "bars": len(selected), "advisory_only": True}


def _post_news_scalp(rows: list[dict[str, float | int]], event_at_ms: int,
                     now_ms: int) -> dict[str, Any]:
    if now_ms - event_at_ms < 10 * 60_000:
        return {"state": "SPIKE_PHASE", "entry_allowed": False,
                "wait_remaining_min": round(max(0, 10 - (now_ms - event_at_ms) / 60_000), 1),
                "advisory_only": True}
    spike = [x for x in rows if event_at_ms <= int(x["ts"]) < event_at_ms + 5 * 60_000]
    if len(spike) < 1:
        return {"state": "NO_SPIKE_DATA", "entry_allowed": False, "advisory_only": True}
    origin = float(spike[0]["open"])
    high = max(float(x["high"]) for x in spike)
    low = min(float(x["low"]) for x in spike)
    last = next((x for x in reversed(rows) if int(x["ts"]) + M5_MS <= now_ms), None)
    if last is None or high <= low:
        return {"state": "NO_CURRENT_DATA", "entry_allowed": False, "advisory_only": True}
    close = float(last["close"])
    spike_close = float(spike[-1]["close"])
    direction = 1 if spike_close >= origin else -1
    size = high - low
    retrace = (high - close) / size if direction > 0 else (close - low) / size
    if (direction > 0 and close < low) or (direction < 0 and close > high):
        return {"state": "FAILURE_REVERSAL", "entry_allowed": True,
                "direction": "SELL" if direction > 0 else "BUY",
                "suggested_entry": close, "confidence": 0.65,
                "advisory_only": True, "manual_review_required": True}
    recent = [float(x["close"]) for x in rows[-3:]]
    reclaim = len(recent) >= 2 and (recent[-1] > recent[0] if direction > 0 else recent[-1] < recent[0])
    if 0.30 <= retrace <= 0.70 and reclaim:
        return {"state": "PULLBACK_OBSERVATION", "entry_allowed": True,
                "direction": "BUY" if direction > 0 else "SELL",
                "suggested_entry": close, "retrace_pct": round(retrace * 100, 1),
                "confidence": 0.72, "advisory_only": True,
                "manual_review_required": True}
    return {"state": "AWAITING_PULLBACK", "entry_allowed": False,
            "direction": "BUY" if direction > 0 else "SELL",
            "retrace_pct": round(retrace * 100, 1), "advisory_only": True}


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
    m5_ohlc = _valid_closed_m5_ohlc(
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
        pre_news = (_pre_news_bias(m5_ohlc, event_at) if event_at > now_ms
                    else {"state": "POST_NEWS", "bias_direction": 0, "confidence": 0.0})
        post_news = (_post_news_scalp(m5_ohlc, event_at, now_ms) if event_at <= now_ms
                     else {"state": "NOT_RELEASED", "entry_allowed": False, "advisory_only": True})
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
            "pre_news_bias": pre_news if impact == "high" else None,
            "post_news_scalp": post_news if impact == "high" else None,
        })
    base["events"] = sorted(summaries, key=lambda x: x["event_at_ms"])
    base["upcoming_alerts"] = sorted(reminders, key=lambda x: x["event_at_ms"])
    base["state"] = "AVAILABLE" if summaries else "NO_RELEVANT_EVENTS"
    base["calendar_source"] = news.get("source")
    base["calendar_timestamp_ms"] = news.get("timestamp_ms")
    return base
