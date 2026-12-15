"""Post-window labels for ELIA98 future-path extrema.

This labels the realized maximum HIGH and minimum LOW in a fixed number of
future completed bars. These are path extrema, not automatically reversal pivots.
No label is available until the full future-bar window has closed.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

LABEL_POLICY_VERSION = "FUTURE_PATH_EXTREMA_V1"


def label_future_path_extrema(
    future_bars: list[dict[str, Any]],
    *,
    forecast_origin_close_ts_ms: int,
    horizon_steps: int,
    frame_ms: int,
    observed_through_ts_ms: int,
) -> dict[str, Any]:
    """Label exact future-path high/low only after all registered bars are observed."""
    for value, code in (
        (forecast_origin_close_ts_ms, "FORECAST_ORIGIN_REQUIRED"),
        (horizon_steps, "HORIZON_STEPS_REQUIRED"),
        (frame_ms, "FRAME_DURATION_REQUIRED"),
        (observed_through_ts_ms, "OBSERVATION_CUTOFF_REQUIRED"),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(code)
    if not isinstance(future_bars, list) or len(future_bars) < horizon_steps:
        raise ValueError("FUTURE_WINDOW_INCOMPLETE")
    selected = future_bars[:horizon_steps]
    clean = []
    previous_ts = forecast_origin_close_ts_ms - frame_ms
    for bar in selected:
        if not isinstance(bar, dict):
            raise ValueError("INVALID_FUTURE_BAR")
        ts = bar.get("ts")
        prices = [bar.get(key) for key in ("open", "high", "low", "close")]
        if not isinstance(ts, int) or isinstance(ts, bool) or ts != previous_ts + frame_ms:
            raise ValueError("INVALID_OR_GAPPED_FUTURE_BAR_TIMESTAMP")
        if bar.get("complete") is False:
            raise ValueError("FUTURE_BAR_NOT_CLOSED")
        if any(not isinstance(value, (int, float)) or isinstance(value, bool)
               or not math.isfinite(value) or value <= 0 for value in prices):
            raise ValueError("INVALID_FUTURE_OHLC_PRICE")
        op, high, low, close = map(float, prices)
        if low > min(op, close) or high < max(op, close) or low > high:
            raise ValueError("INVALID_FUTURE_OHLC_GEOMETRY")
        clean.append({"ts": ts, "open": op, "high": high, "low": low, "close": close})
        previous_ts = ts
    window_end = clean[-1]["ts"] + frame_ms
    if observed_through_ts_ms < window_end:
        raise ValueError("FUTURE_WINDOW_NOT_CLOSED")
    high_index = max(range(horizon_steps), key=lambda index: (clean[index]["high"], -index))
    low_index = min(range(horizon_steps), key=lambda index: (clean[index]["low"], index))
    high_bar, low_bar = clean[high_index], clean[low_index]
    return {
        "label_type": "FUTURE_PATH_EXTREMA_NOT_CONFIRMED_REVERSAL",
        "label_policy_version": LABEL_POLICY_VERSION,
        "forecast_origin_close_ts_ms": forecast_origin_close_ts_ms,
        "label_window_start_ts_ms": clean[0]["ts"],
        "label_window_end_ts_ms": window_end,
        "observed_through_ts_ms": observed_through_ts_ms,
        "future_bar_count": len(clean),
        "source_future_bars": clean,
        "future_bars_sha256": hashlib.sha256(json.dumps(clean, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest(),
        "horizon_steps": horizon_steps,
        "frame_ms": frame_ms,
        "future_high": {
            "price": high_bar["high"],
            "bar_index": high_index + 1,
            "bar_open_ts_ms": high_bar["ts"],
            "event_close_ts_ms": high_bar["ts"] + frame_ms,
        },
        "future_low": {
            "price": low_bar["low"],
            "bar_index": low_index + 1,
            "bar_open_ts_ms": low_bar["ts"],
            "event_close_ts_ms": low_bar["ts"] + frame_ms,
        },
        "interpretation": (
            "REALIZED_MAXIMUM_HIGH_AND_MINIMUM_LOW_WITHIN_FIXED_FUTURE_BAR_WINDOW; "
            "NOT_A_CONFIRMED_REVERSAL_OR_TRADING_SIGNAL"
        ),
        "execution_enabled": False,
    }
