from app.quant_lab.yk65.turning_point_forecast import bootstrap_path_extrema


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
        bars, 12, frame_ms=frame_ms, snapshot_id="test-y k65", simulations=128
    )
    checkpoints = result["checkpoint_points_A_to_F"]
    assert [point["point_id"] for point in checkpoints] == list("ABCDEF")
    assert [point["step"] for point in checkpoints] == [2, 4, 6, 8, 10, 12]
    assert [point["event_time_ms"] for point in checkpoints] == [
        bars[-1]["ts"] + frame_ms + (step - 1) * frame_ms
        for step in (2, 4, 6, 8, 10, 12)
    ]
    for point in checkpoints:
        q = point["price_quantiles"]
        assert q["q05"] <= q["q25"] <= q["q50"] <= q["q75"] <= q["q95"]
        assert point["scenario_status"] == "BASELINE_PATH_ONLY_NO_SCENARIO_APPROVAL"


def test_yk65_does_not_invent_six_checkpoints_for_short_horizon():
    result = bootstrap_path_extrema(
        _bars(), 5, frame_ms=300_000, snapshot_id="short-horizon", simulations=128
    )
    assert result["checkpoint_points_A_to_F"] == []
    assert len(result["forecast_path_points"]) == 5
