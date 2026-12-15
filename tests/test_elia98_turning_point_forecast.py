import math

import pytest

from app.quant_lab.elia98.turning_point_forecast import bootstrap_path_extrema


def sample_bars(count=100):
    rows = []
    close = 1.08
    for index in range(count):
        move = 0.00012 * math.sin(index / 4.0) + 0.000015
        open_price = close
        close = close * math.exp(move)
        high = max(open_price, close) * 1.00035
        low = min(open_price, close) * 0.99965
        rows.append({
            "ts": 1_700_000_000_000 + index * 300_000,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "complete": True,
        })
    return rows


def test_bootstrap_extrema_returns_numeric_price_and_time_quantiles():
    result = bootstrap_path_extrema(
        sample_bars(), 12, frame_ms=300_000, snapshot_id="fixture-v1",
    )
    assert result["estimand"] == "MAXIMUM_FUTURE_HIGH_AND_MINIMUM_FUTURE_LOW_WITHIN_FIXED_HORIZON"
    assert result["future_high"]["price_quantiles"]["q05"] <= result["future_high"]["price_quantiles"]["q50"] <= result["future_high"]["price_quantiles"]["q95"]
    assert result["future_low"]["price_quantiles"]["q05"] <= result["future_low"]["price_quantiles"]["q50"] <= result["future_low"]["price_quantiles"]["q95"]
    assert result["future_high"]["estimated_event_time_ms_quantiles"]["q50"] > result["forecast_origin_close_ts_ms"]
    assert result["future_low"]["estimated_event_time_ms_quantiles"]["q50"] > result["forecast_origin_close_ts_ms"]
    assert result["calibration_status"] == "NOT_CALIBRATED"
    assert result["probability_claim"] is False
    assert result["execution_enabled"] is False


def test_bootstrap_extrema_is_deterministic_for_same_snapshot():
    args = dict(
        bars=sample_bars(), horizon_steps=8, frame_ms=3_600_000,
        snapshot_id="same-snapshot", simulations=256,
    )
    assert bootstrap_path_extrema(**args) == bootstrap_path_extrema(**args)


def test_bootstrap_extrema_rejects_bad_inputs():
    with pytest.raises(ValueError, match="INSUFFICIENT_BOOTSTRAP_HISTORY"):
        bootstrap_path_extrema(sample_bars(20), 8, frame_ms=300_000)
    with pytest.raises(ValueError, match="INVALID_HORIZON_STEPS"):
        bootstrap_path_extrema(sample_bars(), 0, frame_ms=300_000)
    with pytest.raises(ValueError, match="INVALID_SIMULATION_COUNT"):
        bootstrap_path_extrema(sample_bars(), 8, frame_ms=300_000, simulations=10)
    bad = sample_bars()
    bad[50]["low"] = bad[50]["high"] + 1
    with pytest.raises(ValueError, match="INVALID_OHLC_GEOMETRY"):
        bootstrap_path_extrema(bad, 8, frame_ms=300_000)
