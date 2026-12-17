"""Conservative TP/SL outcome review using only validated closed OHLC candles.

This is a market-data proxy, not a broker fill or realized P/L record.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

_TIMEFRAME_MS = {"M5": 5 * 60_000, "M15": 15 * 60_000,
                 "H1": 60 * 60_000, "H4": 4 * 60 * 60_000,
                 "D1": 24 * 60 * 60_000}


def _to_ms(value: Any) -> int | None:
    if isinstance(value, (int, float)):
        return int(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp() * 1000)
    except (TypeError, ValueError, OverflowError):
        return None


def review_signal_outcome(signal: dict[str, Any], candles: list[dict[str, Any]],
                          timeframe: str) -> dict[str, Any]:
    """Review TP/SL touches after the signal record time, without inferring fills."""
    timeframe = str(timeframe or "").upper()
    result = signal.get("result") if isinstance(signal.get("result"), dict) else {}
    created_ms = (_to_ms(result.get("signal_created_ms"))
                  or _to_ms(result.get("created_at_ms"))
                  or _to_ms(signal.get("recorded_at")))
    base = {"method": "CLOSED_OHLC_PROXY", "execution_result_confirmed": False,
            "timeframe": timeframe, "checked_candles": 0, "highest_target_hit": 0}
    if created_ms is None:
        return {**base, "status": "NO_SIGNAL_TIMESTAMP",
                "message": "زمان ثبت سیگنال برای بررسی قطعی در دسترس نیست."}
    if timeframe not in _TIMEFRAME_MS:
        return {**base, "status": "UNSUPPORTED_TIMEFRAME"}
    if not isinstance(candles, list) or not candles:
        return {**base, "status": "INSUFFICIENT_DATA",
                "message": "کندل بسته و معتبر برای بررسی موجود نیست."}
    normalized = []
    for candle in candles:
        if not isinstance(candle, dict):
            continue
        ts = _to_ms(candle.get("ts"))
        try:
            high, low = float(candle["high"]), float(candle["low"])
        except (KeyError, TypeError, ValueError):
            continue
        if ts is None or high < low:
            continue
        normalized.append({"ts": ts, "high": high, "low": low})
    normalized.sort(key=lambda item: item["ts"])
    if not normalized:
        return {**base, "status": "INSUFFICIENT_DATA"}
    if normalized[0]["ts"] > created_ms + _TIMEFRAME_MS[timeframe]:
        return {**base, "status": "INSUFFICIENT_HISTORY",
                "message": "تاریخچه کندل از زمان صدور سیگنال دیرتر آغاز می‌شود."}
    later = [c for c in normalized if c["ts"] > created_ms]
    if not later:
        return {**base, "status": "PENDING",
                "message": "هنوز کندل بسته‌شده‌ای پس از ثبت سیگنال موجود نیست."}
    side = str(signal.get("side") or result.get("side") or "").upper()
    try:
        stop = float(signal.get("stop_loss", result.get("stop_loss")))
        targets_raw = result.get("take_profits") or result.get("targets") or []
        targets = [float(value) for value in targets_raw]
    except (TypeError, ValueError):
        return {**base, "status": "INVALID_LEVELS"}
    if side not in {"BUY", "SELL"} or not targets:
        return {**base, "status": "INVALID_LEVELS"}
    if any(value <= 0 for value in [stop, *targets]):
        return {**base, "status": "INVALID_LEVELS"}
    highest = 0
    checked = 0
    for candle in later:
        checked += 1
        if side == "BUY":
            stop_hit = candle["low"] <= stop
            hit_targets = [index + 1 for index, target in enumerate(targets)
                           if candle["high"] >= target]
        else:
            stop_hit = candle["high"] >= stop
            hit_targets = [index + 1 for index, target in enumerate(targets)
                           if candle["low"] <= target]
        if stop_hit and hit_targets:
            return {**base, "status": "AMBIGUOUS_SAME_CANDLE",
                    "checked_candles": checked, "highest_target_hit": highest,
                    "ambiguous_target": max(hit_targets),
                    "message": "در یک کندل هم هدف و هم حد ضرر لمس شده‌اند؛ ترتیب برخورد قابل اثبات نیست."}
        if stop_hit:
            status = f"STOP_AFTER_TP{highest}" if highest else "SL_HIT"
            return {**base, "status": status, "checked_candles": checked,
                    "highest_target_hit": highest, "message": "حد ضرر در کندل معتبر لمس شد."}
        if hit_targets:
            highest = max(highest, max(hit_targets))
    status = f"TP{highest}_HIT" if highest else "PENDING"
    return {**base, "status": status, "checked_candles": checked,
            "highest_target_hit": highest,
            "message": "برخورد هدف در کندل بسته ثبت شد." if highest else
                       "تا آخرین کندل معتبر، هدف یا حد ضرر لمس نشده است."}
