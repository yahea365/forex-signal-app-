from app.quant_lab.yk65.research_engines import run_research_engines, _validated_bars


def _bars(frame_ms: int, n: int = 80):
    rows = []
    price = 1.10
    for i in range(n):
        change = 0.00012 if i % 3 else -0.00007
        price *= 1 + change
        rows.append({
            "ts": 1_700_000_000_000 + i * frame_ms,
            "open": price - 0.00003,
            "high": price + 0.00015,
            "low": price - 0.00015,
            "close": price,
            "complete": True,
        })
    return rows


def test_yk65_e3_wavelets_only_run_on_m5_and_sub_30_minute_scales():
    snapshot = {
        "data_valid": True,
        "snapshot_id": "e3-sub30m-regression",
        "received_at_ms": 1_700_000_000_000 + 79 * 86_400_000 + 86_400_000,
        "bars": {
            symbol: {
                "M5": _bars(300_000),
                "H1": _bars(3_600_000),
                "H4": _bars(14_400_000),
                "M15": _bars(900_000),
                "D1": _bars(86_400_000),
            }
            for symbol in ("EURUSD", "GBPUSD")
        },
    }
    outputs = run_research_engines(snapshot)
    e3 = [item for item in outputs if item["engine_id"] == "E3"]

    assert len(e3) == 6
    for item in e3:
        if item["horizon"] == "SCALP":
            assert item["state"] == "READY"
            wavelet = item["wavelet"]
            assert wavelet["input_timeframe"] == "M5"
            assert wavelet["detail_window_minutes"] == {"scale_1": 10, "scale_2": 20}
            assert wavelet["maximum_detail_window_minutes"] < 30
            assert set(wavelet["detail_energy"]) == {"scale_1", "scale_2"}
        else:
            assert item["state"] == "WAIT"
            assert item["reason"] == "WAVELET_REQUIRES_M5_INPUT_STRICTLY_UNDER_30_MINUTES"
            assert "wavelet" not in item
            assert "chart_series" not in item



def test_yk65_research_bars_reject_unexplained_intraday_gap():
    rows = _bars(300_000)
    del rows[30:32]
    snapshot = {"received_at_ms": rows[-1]["ts"] + 300_000,
                "bars": {"EURUSD": {"M5": rows}}}
    assert _validated_bars(snapshot, "EURUSD", "M5") is None


def test_yk65_research_bars_retain_long_weekend_closure():
    rows = _bars(300_000)
    for row in rows[40:]:
        row["ts"] += 48 * 60 * 60 * 1000
    snapshot = {"received_at_ms": rows[-1]["ts"] + 300_000,
                "bars": {"EURUSD": {"M5": rows}}}
    assert len(_validated_bars(snapshot, "EURUSD", "M5")) == 80


def test_yk65_research_bars_reject_future_or_unclosed_candle():
    rows = _bars(300_000)
    received_at_ms = rows[-1]["ts"] + 300_000 - 1
    snapshot = {
        "received_at_ms": received_at_ms,
        "bars": {"EURUSD": {"M5": rows}},
    }
    assert _validated_bars(snapshot, "EURUSD", "M5") is None


def test_yk65_research_bars_allow_latest_candle_only_after_full_close():
    rows = _bars(300_000)
    snapshot = {
        "received_at_ms": rows[-1]["ts"] + 300_000,
        "bars": {"EURUSD": {"M5": rows}},
    }
    assert len(_validated_bars(snapshot, "EURUSD", "M5")) == len(rows)


def test_yk65_research_bars_require_receive_clock():
    rows = _bars(300_000)
    assert _validated_bars({"bars": {"EURUSD": {"M5": rows}}},
                           "EURUSD", "M5") is None
