import pytest
from candle_quality_gate_step49 import validate_candle_series

NOW = 1_800_000_000_000
D = 300_000

def bars(n=3):
    return [{"ts": NOW - (n-i)*D, "open": 1.1, "high": 1.11,
             "low": 1.09, "close": 1.105, "complete": True} for i in range(n)]

def test_valid_closed_series_passes():
    assert validate_candle_series(bars(), timeframe="M5", now_utc_ms=NOW)["status"] == "PASS"

def test_incomplete_candle_rejected():
    rows = bars(); rows[-1]["complete"] = False
    assert "ROW_2_NOT_CONFIRMED_CLOSED" in validate_candle_series(rows, timeframe="M5", now_utc_ms=NOW)["reasons"]

def test_future_or_not_yet_closed_rejected():
    rows = bars(); rows[-1]["ts"] = NOW
    result = validate_candle_series(rows, timeframe="M5", now_utc_ms=NOW)
    assert result["status"] == "REJECT"

def test_duplicate_timestamp_rejected():
    rows = bars(); rows[-1]["ts"] = rows[-2]["ts"]
    assert "TIMESTAMPS_NOT_STRICTLY_INCREASING" in validate_candle_series(rows, timeframe="M5", now_utc_ms=NOW)["reasons"]

def test_large_gap_rejected():
    rows = bars(); rows[0]["ts"] = NOW - 6*D; rows[1]["ts"] = NOW - 5*D; rows[2]["ts"] = NOW - D
    assert "CANDLE_GAP_EXCEEDS_LIMIT" in validate_candle_series(rows, timeframe="M5", now_utc_ms=NOW)["reasons"]

def test_invalid_ohlc_rejected():
    rows = bars(); rows[-1]["high"] = 1.0
    assert "ROW_2_INVALID_OHLC_RELATION" in validate_candle_series(rows, timeframe="M5", now_utc_ms=NOW)["reasons"]

def test_stale_series_rejected():
    rows = bars(); rows = [{**r, "ts": r["ts"] - 20*D} for r in rows]
    assert "LATEST_CANDLE_STALE" in validate_candle_series(rows, timeframe="M5", now_utc_ms=NOW)["reasons"]

def test_bad_timeframe_raises():
    with pytest.raises(ValueError): validate_candle_series([], timeframe="M1", now_utc_ms=NOW)
