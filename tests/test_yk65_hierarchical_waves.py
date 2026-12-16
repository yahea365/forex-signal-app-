from app.quant_lab.yk65.research_engines import FORECAST_STEPS, _build_wave_lab
from app.quant_lab.yk65.wave_hierarchy import attach_parent_waves, identify_atr_adaptive_swings


def _bars(scale: float, n: int = 70):
    rows = []
    price = 1.1000
    for i in range(n):
        # Alternating multi-bar legs create reversals while preserving valid OHLC.
        phase = (i // 8) % 2
        drift = scale * (0.0007 if phase == 0 else -0.00065)
        next_price = price + drift
        high = max(price, next_price) + scale * 0.00012
        low = min(price, next_price) - scale * 0.00012
        rows.append({
            "ts": 1_700_000_000_000 + i * 14_400_000,
            "open": price, "high": high, "low": low, "close": next_price,
        })
        price = next_price
    return rows


def test_multi_day_horizon_is_five_days_of_h4_bars():
    assert FORECAST_STEPS["MULTI_DAY"] == 30
    assert FORECAST_STEPS["MULTI_DAY"] * 4 == 120


def test_h4_medium_wave_threshold_scales_with_market_volatility():
    calm = identify_atr_adaptive_swings(_bars(0.5))
    volatile = identify_atr_adaptive_swings(_bars(2.0))
    assert calm["state"] == volatile["state"] == "READY"
    assert calm["timeframe"] == volatile["timeframe"] == "H4"
    assert calm["wave_class"] == volatile["wave_class"] == "MEDIUM_WAVE"
    assert calm["fixed_pip_wave_size"] is False
    assert volatile["adaptive_reversal_threshold_price"] > calm["adaptive_reversal_threshold_price"]


def test_unconfirmed_last_h4_leg_is_not_promoted_to_confirmed_pivot():
    result = identify_atr_adaptive_swings(_bars(1.0))
    assert result["state"] == "READY"
    if result["waves"]:
        assert result["waves"][-1]["status"] in {
            "UNCONFIRMED_CURRENT_LEG", "CONFIRMED_BY_LATER_REVERSAL"
        }
    assert result["probability"] is None
    assert result["execution_enabled"] is False


def test_same_adaptive_detector_supports_d1_major_parent_waves():
    daily = []
    price = 1.1000
    for i in range(70):
        phase = (i // 10) % 2
        next_price = price + (0.0018 if phase == 0 else -0.0016)
        daily.append({
            "ts": 1_700_000_000_000 + i * 86_400_000,
            "open": price,
            "high": max(price, next_price) + 0.0003,
            "low": min(price, next_price) - 0.0003,
            "close": next_price,
        })
        price = next_price
    result = identify_atr_adaptive_swings(
        daily, timeframe="D1", frame_ms=86_400_000, wave_class="MAJOR_WAVE"
    )
    assert result["state"] == "READY"
    assert result["timeframe"] == "D1"
    assert result["wave_class"] == "MAJOR_WAVE"
    assert result["waves"]
    assert all("duration_bars" in wave for wave in result["waves"])


def test_h4_medium_waves_are_linked_to_their_overlapping_d1_parent():
    medium = {
        "waves": [{
            "wave_id": "W1", "direction": "UP",
            "start_time_ms": 10, "end_time_ms": 30,
            "status": "CONFIRMED_BY_LATER_REVERSAL",
        }]
    }
    major = {
        "waves": [{
            "wave_id": "W3", "direction": "UP",
            "start_time_ms": 0, "end_time_ms": 40,
            "status": "CONFIRMED_BY_LATER_REVERSAL",
        }]
    }
    linked = attach_parent_waves(medium, major)
    child = linked["waves"][0]
    assert child["parent_wave_id"] == "W3"
    assert child["parent_alignment"] == "ALIGNED_WITH_D1_PARENT"
    assert child["parent_time_overlap_ms"] == 20
    assert medium["waves"][0].get("parent_wave_id") is None


def test_h4_counter_move_is_not_mislabeled_as_d1_trend_alignment():
    medium = {
        "waves": [{
            "wave_id": "W2", "direction": "DOWN",
            "start_time_ms": 10, "end_time_ms": 30,
            "status": "CONFIRMED_BY_LATER_REVERSAL",
        }]
    }
    major = {
        "waves": [{
            "wave_id": "W1", "direction": "UP",
            "start_time_ms": 0, "end_time_ms": 40,
            "status": "CONFIRMED_BY_LATER_REVERSAL",
        }]
    }
    child = attach_parent_waves(medium, major)["waves"][0]
    assert child["parent_alignment"] == "COUNTER_MOVE_WITHIN_D1_PARENT"


def test_wave_lab_builds_four_distinct_real_candle_layers():
    base = 1_700_000_000_000
    frames = {"D1": 86_400_000, "H4": 14_400_000, "M15": 900_000, "M5": 300_000}
    symbol_bars = {}
    for timeframe, frame_ms in frames.items():
        rows = []
        price = 1.1000
        for i in range(70):
            phase = (i // 8) % 2
            next_price = price + (0.0007 if phase == 0 else -0.00065)
            rows.append({
                "ts": base + i * frame_ms, "open": price,
                "high": max(price, next_price) + 0.00012,
                "low": min(price, next_price) - 0.00012,
                "close": next_price,
            })
            price = next_price
        symbol_bars[timeframe] = rows
    lab = _build_wave_lab({"bars": {"EURUSD": symbol_bars}}, "EURUSD")
    assert lab["state"] == "READY"
    assert lab["hierarchy"]["major"] == "D1"
    assert lab["hierarchy"]["medium"] == "H4"
    assert lab["hierarchy"]["wavelets"] == ["M15", "M5"]
    assert lab["hierarchy"]["H4_is_wavelet"] is False
    assert all(len(lab["layers"][tf]["candles"]) == 70 for tf in frames)
    assert lab["layers"]["M15"]["wavelet_detail_energy"] is not None
    assert lab["layers"]["M5"]["wavelet_detail_energy"] is not None
    assert lab["layers"]["H4"]["wavelet_detail_energy"] is None
    assert lab["execution_enabled"] is False


def test_wavelet_detail_series_contains_time_ordered_haar_coefficients():
    from app.quant_lab.yk65.research_engines import _wavelet_detail_series

    returns = [((i % 7) - 3) * 0.0001 for i in range(128)]
    series = _wavelet_detail_series(returns)
    assert set(series) == {"scale_1", "scale_2", "scale_4", "scale_8"}
    for rows in series.values():
        assert rows
        assert all(isinstance(row["index"], int) for row in rows)
        assert all(isinstance(row["value"], float) for row in rows)
        assert [row["index"] for row in rows] == sorted(row["index"] for row in rows)
