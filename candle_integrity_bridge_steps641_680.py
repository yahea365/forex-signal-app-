"""Fail-closed candle integrity audit for stages 641-680.

This module audits supplied bars only. It never fetches, repairs, interpolates,
forward-fills, or creates market data and never places orders.
"""
from __future__ import annotations
from typing import Any
from datetime import datetime, timezone
import math

SUPPORTED_SYMBOLS = {"EURUSD", "GBPUSD"}
SUPPORTED_TIMEFRAMES = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}

def _weekend_gap_allowed(previous_ts: int, current_ts: int, timeframe: str) -> bool:
    gap = current_ts - previous_ts
    if gap <= SUPPORTED_TIMEFRAMES[timeframe] or gap > 72 * 60 * 60_000:
        return False
    previous = datetime.fromtimestamp(previous_ts / 1000, tz=timezone.utc)
    current = datetime.fromtimestamp(current_ts / 1000, tz=timezone.utc)
    return previous.weekday() == 4 and current.weekday() in (6, 0)


def audit_candle_series(rows: Any, timeframe: str, *, now_ms: int,
                        max_age_bars: int = 3) -> dict[str, Any]:
    if timeframe not in SUPPORTED_TIMEFRAMES:
        return {"status": "WAIT", "reason": "unsupported_timeframe", "count": 0, "errors": ["unsupported_timeframe"]}
    if not isinstance(rows, list) or not rows:
        return {"status": "WAIT", "reason": "missing_candles", "count": 0, "errors": ["missing_candles"]}
    interval = SUPPORTED_TIMEFRAMES[timeframe]
    errors: list[str] = []
    previous_ts = None
    seen = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"row_{index}_not_object"); continue
        try:
            raw_ts = row.get("ts", row.get("timestamp"))
            if isinstance(raw_ts, bool) or not isinstance(raw_ts, int):
                raise ValueError("timestamp_must_be_integer_milliseconds")
            raw_prices = [row[k] for k in ("open", "high", "low", "close")]
            if any(isinstance(value, bool) for value in raw_prices):
                raise ValueError("boolean_price_not_allowed")
            ts = raw_ts
            o, h, l, c = (float(value) for value in raw_prices)
        except (TypeError, ValueError, KeyError, OverflowError):
            errors.append(f"row_{index}_invalid_fields"); continue
        if ts in seen: errors.append(f"row_{index}_duplicate_timestamp")
        seen.add(ts)
        if previous_ts is not None:
            if ts <= previous_ts: errors.append(f"row_{index}_out_of_order")
            else:
                gap = ts - previous_ts
                # FX providers may omit a small number of no-trade bars.
                # Never synthesize them; reject gaps larger than three intervals.
                if gap > interval * 3 and not _weekend_gap_allowed(previous_ts, ts, timeframe):
                    errors.append(f"row_{index}_time_gap")
        previous_ts = ts
        if not all(math.isfinite(x) and x > 0 for x in (o,h,l,c)):
            errors.append(f"row_{index}_invalid_ohlc"); continue
        if h < max(o,c,l) or l > min(o,c,h):
            errors.append(f"row_{index}_ohlc_relationship")
        if ts > now_ms:
            errors.append(f"row_{index}_future_timestamp")
    try:
        raw_last_ts = rows[-1].get("ts", rows[-1].get("timestamp"))
        if isinstance(raw_last_ts, bool) or not isinstance(raw_last_ts, int):
            raise ValueError("timestamp_must_be_integer_milliseconds")
        last_ts = raw_last_ts
        age = now_ms - last_ts
        if age < 0: errors.append("latest_timestamp_in_future")
        elif age > interval * (4 if timeframe == "D1" else max_age_bars): errors.append("latest_candle_stale")
    except (TypeError, ValueError, AttributeError):
        age = None
    return {"status": "PASS" if not errors else "WAIT",
            "reason": "candle_series_valid" if not errors else "candle_integrity_failed",
            "count": len(rows), "latest_age_ms": age, "errors": errors}

def audit_snapshot_candles(snapshot: Any, *, now_ms: int) -> dict[str, Any]:
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("bars"), dict):
        return {"status": "WAIT", "symbols": {}, "reason": "missing_bars"}
    results = {}
    for symbol in sorted(SUPPORTED_SYMBOLS):
        frames = snapshot["bars"].get(symbol)
        if not isinstance(frames, dict):
            results[symbol] = {"status": "WAIT", "reason": "missing_symbol_bars", "timeframes": {}}
            continue
        frame_results = {tf: audit_candle_series(frames.get(tf), tf, now_ms=now_ms)
                         for tf in SUPPORTED_TIMEFRAMES if tf in frames}
        required = ("M5", "M15", "H1")
        missing = [tf for tf in required if tf not in frames]
        status = "PASS" if not missing and all(v["status"] == "PASS" for v in frame_results.values()) else "WAIT"
        results[symbol] = {"status": status, "missing_required": missing, "timeframes": frame_results}
    overall = "PASS" if all(v["status"] == "PASS" for v in results.values()) else "WAIT"
    return {"status": overall, "symbols": results,
            "reason": "all_candle_series_valid" if overall == "PASS" else "candle_integrity_not_proven"}
