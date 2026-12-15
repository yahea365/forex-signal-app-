from app.quant_lab.yk65.turning_point_forecast import bootstrap_path_extrema
from app.quant_lab.yk65.forecast_ledger import _validate_forecast_record_inputs


def _bars(frame_ms=300_000, n=60):
    rows = []
    price = 1.10
    for index in range(n):
        price *= 1.0001 if index % 2 == 0 else 0.99995
        rows.append({
            "ts": 1_700_000_000_000 + index * frame_ms,
            "open": price - 0.00005,
            "high": price + 0.00020,
            "low": price - 0.00020,
            "close": price,
            "complete": True,
        })
    return rows


def test_yk65_bootstrap_forecast_has_six_ordered_price_time_checkpoints():
    frame_ms = 300_000
    bars = _bars(frame_ms)
    result = bootstrap_path_extrema(
        bars, 12, frame_ms=frame_ms, snapshot_id="test-yk65", simulations=128
    )
    checkpoints = result["checkpoint_points_A_to_F"]
    assert [point["point_id"] for point in checkpoints] == list("ABCDEF")
    assert [point["step"] for point in checkpoints] == [0, 2, 5, 7, 10, 12]
    assert checkpoints[0]["point_role"] == "CURRENT_PRICE_REFERENCE"
    assert checkpoints[0]["price_quantiles"]["q50"] == bars[-1]["close"]
    assert [point["event_time_ms"] for point in checkpoints] == [
        bars[-1]["ts"] + frame_ms + max(0, step - 1) * frame_ms
        for step in (0, 2, 5, 7, 10, 12)
    ]
    for point in checkpoints:
        q = point["price_quantiles"]
        assert q["q05"] <= q["q25"] <= q["q50"] <= q["q75"] <= q["q95"]
        if point["point_id"] == "A":
            assert point["scenario_status"] == "OBSERVED_ORIGIN_NOT_A_FUTURE_PREDICTION"
        else:
            assert point["scenario_status"] == "BASELINE_PATH_ONLY_NO_SCENARIO_APPROVAL"


def test_yk65_A_to_F_spans_current_price_through_shortest_horizon():
    result = bootstrap_path_extrema(
        _bars(), 5, frame_ms=300_000, snapshot_id="short-horizon", simulations=128
    )
    checkpoints = result["checkpoint_points_A_to_F"]
    assert [point["point_id"] for point in checkpoints] == list("ABCDEF")
    assert [point["step"] for point in checkpoints] == [0, 1, 2, 3, 4, 5]
    assert len(result["forecast_path_points"]) == 5



def test_yk65_ledger_accepts_valid_A_to_F_and_rejects_wrong_current_price():
    frame_ms = 300_000
    bars = _bars(frame_ms)
    forecast = bootstrap_path_extrema(
        bars, 12, frame_ms=frame_ms, snapshot_id="ledger-validation", simulations=128
    )
    cutoff = bars[-1]["ts"] + frame_ms
    _validate_forecast_record_inputs(
        bars=bars, forecast=forecast, data_cutoff_ts_ms=cutoff,
        horizon_steps=12, frame_ms=frame_ms,
    )

    corrupted = {**forecast, "checkpoint_points_A_to_F": [
        dict(point, price_quantiles=dict(point["price_quantiles"]))
        for point in forecast["checkpoint_points_A_to_F"]
    ]}
    corrupted["checkpoint_points_A_to_F"][0]["price_quantiles"] = {
        key: value + 0.0001
        for key, value in corrupted["checkpoint_points_A_to_F"][0]["price_quantiles"].items()
    }
    try:
        _validate_forecast_record_inputs(
            bars=bars, forecast=corrupted, data_cutoff_ts_ms=cutoff,
            horizon_steps=12, frame_ms=frame_ms,
        )
    except ValueError as exc:
        assert str(exc) == "YK65_CURRENT_PRICE_REFERENCE_MISMATCH"
    else:
        raise AssertionError("Ledger accepted an A checkpoint that differs from the observed close")
