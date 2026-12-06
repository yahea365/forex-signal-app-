"""Step 49: strict closed-candle validation; never repairs or fills market data."""
from __future__ import annotations
import math
from typing import Any

TIMEFRAME_MS = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000,
                "H4": 14_400_000, "D1": 86_400_000}
DEFAULT_MAX_AGE_MS = {"M5": 15 * 60_000, "M15": 45 * 60_000,
                      "H1": 3 * 60 * 60_000, "H4": 12 * 60 * 60_000,
                      "D1": 48 * 60 * 60_000}


def validate_candle_series(rows: Any, *, timeframe: str, now_utc_ms: int,
                           min_bars: int = 2, max_age_ms: int | None = None,
                           max_gap_bars: int = 1) -> dict[str, Any]:
    """Validate already-normalized UTC candles. `ts` denotes candle open time."""
    tf = timeframe.upper() if isinstance(timeframe, str) else ""
    if tf not in TIMEFRAME_MS:
        raise ValueError("unsupported timeframe")
    if isinstance(now_utc_ms, bool) or not isinstance(now_utc_ms, int) or now_utc_ms < 0:
        raise ValueError("now_utc_ms must be a non-negative integer")
    if isinstance(min_bars, bool) or not isinstance(min_bars, int) or min_bars < 1:
        raise ValueError("min_bars must be a positive integer")
    if isinstance(max_gap_bars, bool) or not isinstance(max_gap_bars, int) or max_gap_bars < 0:
        raise ValueError("max_gap_bars must be a non-negative integer")
    duration = TIMEFRAME_MS[tf]
    age_limit = DEFAULT_MAX_AGE_MS[tf] if max_age_ms is None else max_age_ms
    if isinstance(age_limit, bool) or not isinstance(age_limit, int) or age_limit < 0:
        raise ValueError("max_age_ms must be a non-negative integer")
    if not isinstance(rows, list):
        return {"status": "REJECT", "timeframe": tf, "reasons": ["CANDLES_NOT_LIST"], "bars": 0}

    reasons: list[str] = []
    previous_ts = None
    gaps = 0
    accepted: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            reasons.append(f"ROW_{index}_NOT_OBJECT"); continue
        ts = row.get("ts")
        if isinstance(ts, bool) or not isinstance(ts, int) or ts < 0:
            reasons.append(f"ROW_{index}_INVALID_TIMESTAMP"); continue
        if ts % duration:
            reasons.append(f"ROW_{index}_MISALIGNED_TIMESTAMP"); continue
        values = [row.get(k) for k in ("open", "high", "low", "close")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in values):
            reasons.append(f"ROW_{index}_INVALID_OHLC"); continue
        o, h, low, c = map(float, values)
        if low > min(o, c) or h < max(o, c) or low > h:
            reasons.append(f"ROW_{index}_INVALID_OHLC_RELATION"); continue
        if row.get("complete") is not True:
            reasons.append(f"ROW_{index}_NOT_CONFIRMED_CLOSED"); continue
        if ts + duration > now_utc_ms:
            reasons.append(f"ROW_{index}_CANDLE_NOT_CLOSED_BY_NOW"); continue
        if previous_ts is not None:
            if ts <= previous_ts:
                reasons.append("TIMESTAMPS_NOT_STRICTLY_INCREASING")
                continue
            delta = ts - previous_ts
            if delta > duration:
                missing = delta // duration - 1
                gaps += missing
                if missing > max_gap_bars:
                    reasons.append("CANDLE_GAP_EXCEEDS_LIMIT")
        previous_ts = ts
        accepted.append(dict(row))

    if len(accepted) < min_bars:
        reasons.append("INSUFFICIENT_VALID_CANDLES")
    if accepted:
        age = now_utc_ms - (accepted[-1]["ts"] + duration)
        if age > age_limit:
            reasons.append("LATEST_CANDLE_STALE")
    else:
        age = None
        reasons.append("NO_VALID_CANDLES")
    status = "PASS" if not reasons else "REJECT"
    return {"status": status, "timeframe": tf, "bars": len(accepted),
            "latest_open_utc_ms": accepted[-1]["ts"] if accepted else None,
            "latest_close_utc_ms": accepted[-1]["ts"] + duration if accepted else None,
            "latest_age_ms": age, "gap_bars": gaps, "reasons": sorted(set(reasons)),
            "validated_candles": accepted if status == "PASS" else []}
