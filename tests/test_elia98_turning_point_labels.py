import pytest

from app.quant_lab.elia98.turning_point_labels import (
    LABEL_POLICY_VERSION, label_future_path_extrema,
)


def _future(origin, count=12):
    rows = []
    for index in range(count):
        open_price = 1.08 + index * 0.00001
        close = open_price + 0.00001
        rows.append({
            "ts": origin + index * 300_000,
            "open": open_price,
            "high": max(open_price, close) + (0.0005 if index == 4 else 0.0001),
            "low": min(open_price, close) - (0.0004 if index == 8 else 0.0001),
            "close": close,
            "complete": True,
        })
    return rows


def test_future_path_extrema_labels_exact_future_high_low_and_timing():
    origin = 1_700_000_000_000
    bars = _future(origin)
    observed = bars[-1]["ts"] + 300_000
    result = label_future_path_extrema(
        bars, forecast_origin_close_ts_ms=origin, horizon_steps=12,
        frame_ms=300_000, observed_through_ts_ms=observed,
    )
    assert result["label_policy_version"] == LABEL_POLICY_VERSION
    assert result["label_type"] == "FUTURE_PATH_EXTREMA_NOT_CONFIRMED_REVERSAL"
    assert result["future_high"]["bar_index"] == 5
    assert result["future_low"]["bar_index"] == 9
    assert result["future_high"]["event_close_ts_ms"] == bars[4]["ts"] + 300_000
    assert result["future_low"]["event_close_ts_ms"] == bars[8]["ts"] + 300_000
    assert result["execution_enabled"] is False


def test_future_path_extrema_requires_all_future_bars_and_confirmation():
    origin = 1_700_000_000_000
    bars = _future(origin)
    with pytest.raises(ValueError, match="FUTURE_WINDOW_INCOMPLETE"):
        label_future_path_extrema(
            bars[:11], forecast_origin_close_ts_ms=origin, horizon_steps=12,
            frame_ms=300_000, observed_through_ts_ms=bars[-1]["ts"] + 300_000,
        )
    with pytest.raises(ValueError, match="FUTURE_WINDOW_NOT_CLOSED"):
        label_future_path_extrema(
            bars, forecast_origin_close_ts_ms=origin, horizon_steps=12,
            frame_ms=300_000, observed_through_ts_ms=bars[-1]["ts"],
        )


def test_future_path_extrema_rejects_unclosed_or_invalid_future_bar():
    origin = 1_700_000_000_000
    bars = _future(origin)
    bars[5]["complete"] = False
    with pytest.raises(ValueError, match="FUTURE_BAR_NOT_CLOSED"):
        label_future_path_extrema(
            bars, forecast_origin_close_ts_ms=origin, horizon_steps=12,
            frame_ms=300_000, observed_through_ts_ms=bars[-1]["ts"] + 300_000,
        )
