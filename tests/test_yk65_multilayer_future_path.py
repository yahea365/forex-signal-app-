from app.quant_lab.yk65.multilayer_future_path import build_multilayer_future_path


def _bars(frame_ms: int, n: int = 80):
    rows = []
    price = 1.10
    for i in range(n):
        drift = (0.00015 if (i // 8) % 2 == 0 else -0.00008)
        price *= 1 + drift
        rows.append({
            "ts": 1_700_000_000_000 + i * frame_ms,
            "open": price - 0.00005,
            "high": price + 0.00030,
            "low": price - 0.00030,
            "close": price,
            "complete": True,
        })
    return rows


def test_yk65_hierarchy_keeps_h4_medium_and_wavelets_under_30_minutes():
    snapshot = {
        "snapshot_id": "test-snapshot",
        "received_at_ms": 1_700_000_000_000 + 79 * 86_400_000 + 86_400_000,
        "bars": {
            "EURUSD": {
                "D1": _bars(86_400_000),
                "H4": _bars(14_400_000),
                "M15": _bars(900_000),
                "M5": _bars(300_000),
            }
        },
    }
    result = build_multilayer_future_path(snapshot, "EURUSD")
    assert result["state"] == "RESEARCH_BASELINE_READY"
    layers = {item["frame"]: item for item in result["layers"]}
    assert layers["D1"]["layer"] == "MAJOR_WAVE"
    assert layers["H4"]["layer"] == "MEDIUM_WAVE"
    assert layers["M15"]["layer"] == "WAVELET"
    assert layers["M5"]["layer"] == "WAVELET"
    assert layers["H4"]["frame_duration_ms"] == 14_400_000
    assert layers["M15"]["frame_duration_ms"] < 1_800_000
    assert layers["M5"]["frame_duration_ms"] < 1_800_000
    for layer in layers.values():
        assert layer["state"] == "RESEARCH_BASELINE_READY"
        assert layer["points"]
        assert len(layer["historical_bars"]) == 48
        assert layer["historical_bars"][-1]["ts"] == layer["last_observed_bar_ts_ms"]
        assert layer["historical_bars"][-1]["close"] == layer["last_observed_close"]
        for point in layer["points"]:
            assert point["q05"] <= point["q25"] <= point["q50"] <= point["q75"] <= point["q95"]
    assert result["execution_enabled"] is False
    assert result["scientific_status"] == "RESEARCH_BASELINE_NOT_VALIDATED"


def test_yk65_missing_sub_30_minute_data_is_partial_not_fabricated():
    snapshot = {
        "snapshot_id": "partial",
        "received_at_ms": 1_700_000_000_000 + 79 * 86_400_000 + 86_400_000,
        "bars": {"GBPUSD": {"D1": _bars(86_400_000), "H4": _bars(14_400_000)}},
    }
    result = build_multilayer_future_path(snapshot, "GBPUSD")
    assert result["state"] == "PARTIAL_DATA"
    by_frame = {item["frame"]: item for item in result["layers"]}
    assert by_frame["D1"]["state"] == "RESEARCH_BASELINE_READY"
    assert by_frame["H4"]["state"] == "RESEARCH_BASELINE_READY"
    assert by_frame["M15"]["state"] == "WAIT"
    assert by_frame["M5"]["state"] == "WAIT"
    assert by_frame["M15"]["points"] == []



def test_yk65_rejects_unexplained_intraday_gap_in_wavelet_series():
    m5 = _bars(300_000)
    del m5[30:32]  # 15-minute timestamp jump: three expected M5 intervals.
    snapshot = {
        "snapshot_id": "m5-gap",
        "received_at_ms": 1_700_000_000_000 + 79 * 86_400_000 + 86_400_000,
        "bars": {
            "EURUSD": {
                "D1": _bars(86_400_000),
                "H4": _bars(14_400_000),
                "M15": _bars(900_000),
                "M5": m5,
            }
        },
    }
    result = build_multilayer_future_path(snapshot, "EURUSD")
    layers = {item["frame"]: item for item in result["layers"]}
    assert result["state"] == "PARTIAL_DATA"
    assert layers["M5"]["state"] == "WAIT"
    assert layers["M5"]["reason"] == "INSUFFICIENT_VALID_CLOSED_BARS"
    assert layers["M5"]["points"] == []



def test_yk65_multilayer_rejects_latest_candle_not_yet_closed():
    snapshot = {
        "snapshot_id": "unclosed",
        "received_at_ms": 1_700_000_000_000 + 79 * 300_000 + 300_000 - 1,
        "bars": {"EURUSD": {}
            "D1": _bars(86_400_000),
            "H4": _bars(14_400_000),
            "M15": _bars(900_000),
            "M5": _bars(300_000),
        }},
    }
    result = build_multilayer_future_path(snapshot, "EURUSD")
    assert result["state"] == "PARTIAL_DATA"
    assert all(layer["state"] == "WAIT" for layer in result["layers"])
    assert all(layer["points"] == [] for layer in result["layers"])
