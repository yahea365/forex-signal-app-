import pytest

from app.quant_lab.yk65.forecast_ledger import list_forecasts, record_forecast


@pytest.mark.parametrize(
    ("symbol", "horizon", "timeframe", "frame_ms"),
    [
        ("EURUSD", "SCALP", "M5", 300_000),
        ("GBPUSD", "SCALP", "M5", 300_000),
        ("EURUSD", "SWING", "H1", 3_600_000),
        ("GBPUSD", "SWING", "H1", 3_600_000),
        ("EURUSD", "MULTI_DAY", "H4", 14_400_000),
        ("GBPUSD", "MULTI_DAY", "H4", 14_400_000),
    ],
)
def test_yk65_ledger_accepts_both_symbols_and_all_horizons(
    symbol, horizon, timeframe, frame_ms
):
    with pytest.raises(ValueError, match="FORECAST_INPUT_BARS_REQUIRED"):
        record_forecast(
            symbol=symbol,
            horizon=horizon,
            timeframe=timeframe,
            snapshot_id="test-snapshot",
            data_cutoff_ts_ms=1_700_000_000_000,
            data_received_at_ms=1_700_000_000_001,
            bars=[],
            forecast={},
            horizon_steps=12,
            frame_ms=frame_ms,
            path=":memory:",
        )


def test_yk65_ledger_rejects_horizon_timeframe_mismatch():
    with pytest.raises(ValueError, match="YK65_HORIZON_TIMEFRAME_MISMATCH"):
        record_forecast(
            symbol="GBPUSD",
            horizon="SWING",
            timeframe="M5",
            snapshot_id="test-snapshot",
            data_cutoff_ts_ms=1_700_000_000_000,
            data_received_at_ms=1_700_000_000_001,
            bars=[],
            forecast={},
            horizon_steps=12,
            frame_ms=300_000,
            path=":memory:",
        )


@pytest.mark.parametrize("symbol", ["EURUSD", "GBPUSD", None])
def test_yk65_ledger_can_query_each_symbol_or_all(symbol):
    result = list_forecasts(limit=20, symbol=symbol, path=":memory:")
    assert result["items"] == []
    assert result["count"] == 0
    assert result["append_only"] is True


def test_forecast_api_persists_the_selected_symbol_and_horizon(monkeypatch):
    from app.quant_lab.yk65 import router as yk_router

    captured = {}
    snapshot = {
        "provider": "ELIA_QUANT_SHARED_READ_ONLY",
        "snapshot_id": "route-test-snapshot",
        "received_at_ms": 2_000_000_000_000,
    }
    bars = [
        {"ts": 1_999_000_000_000 + i * 3_600_000,
         "open": 1.10, "high": 1.101, "low": 1.099, "close": 1.10,
         "complete": True}
        for i in range(41)
    ]
    snapshot["received_at_ms"] = bars[-1]["ts"] + 3_600_000 + 1_000

    monkeypatch.setattr(yk_router, "_shared_quant_snapshot",
                        lambda: (snapshot, {"quotes": {"GBPUSD": {"state": "FRESH"}}}))
    monkeypatch.setattr(yk_router, "_validated_bars",
                        lambda _snapshot, symbol, timeframe: bars if (symbol, timeframe) == ("GBPUSD", "H1") else [])
    monkeypatch.setattr(yk_router, "bootstrap_path_extrema",
                        lambda *args, **kwargs: {"model": "route-test"})
    def fake_record_forecast(**kwargs):
        captured.update(kwargs)
        return {"state": "RECORDED", "forecast_id": "route-test-id"}
    monkeypatch.setattr(yk_router, "record_forecast", fake_record_forecast)

    result = yk_router.yk65_create_first_slice_forecast(
        symbol="GBPUSD", horizon="SWING", horizon_steps=12
    )
    assert result["forecast_record"]["forecast_id"] == "route-test-id"
    assert captured["symbol"] == "GBPUSD"
    assert captured["horizon"] == "SWING"
    assert captured["timeframe"] == "H1"
    assert captured["frame_ms"] == 3_600_000
    assert captured["horizon_steps"] == 12


def test_yk65_forecast_baseline_emits_six_ordered_price_time_checkpoints():
    from app.quant_lab.yk65.forecast_ledger import _validate_forecast_record_inputs
    from app.quant_lab.yk65.turning_point_forecast import bootstrap_path_extrema

    frame_ms = 300_000
    bars = []
    price = 1.10
    for index in range(60):
        price *= 1.0001 if index % 2 == 0 else 0.99995
        bars.append({
            "ts": 1_700_000_000_000 + index * frame_ms,
            "open": price - 0.00005,
            "high": price + 0.00020,
            "low": price - 0.00020,
            "close": price,
            "complete": True,
        })
    forecast = bootstrap_path_extrema(
        bars, 12, frame_ms=frame_ms, snapshot_id="yk65-a-f-test", simulations=128
    )
    checkpoints = forecast["checkpoint_points_A_to_F"]
    assert [point["point_id"] for point in checkpoints] == list("ABCDEF")
    assert [point["step"] for point in checkpoints] == [2, 4, 6, 8, 10, 12]
    assert all(point["event_time_ms"] > 0 for point in checkpoints)
    assert all(
        point["price_quantiles"]["q05"] <= point["price_quantiles"]["q25"]
        <= point["price_quantiles"]["q50"] <= point["price_quantiles"]["q75"]
        <= point["price_quantiles"]["q95"]
        for point in checkpoints
    )
    _validate_forecast_record_inputs(
        bars=bars, forecast=forecast,
        data_cutoff_ts_ms=bars[-1]["ts"] + frame_ms,
        horizon_steps=12, frame_ms=frame_ms,
    )
