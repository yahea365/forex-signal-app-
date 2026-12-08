from engine_comparison_v1 import compare_snapshot


def test_comparison_fails_closed_without_market_snapshot():
    result = compare_snapshot({}, 2_000_000_000_000)
    assert result["ok"] is True
    assert result["execution_enabled"] is False
    for symbol in ("EURUSD", "GBPUSD"):
        for mode in ("SCALP", "SWING"):
            for engine in ("ENGINE_V1", "ENGINE_V2", "ELIA_V3"):
                item = result["symbols"][symbol][mode][engine]
                assert item["status"] == "WAIT"
                assert item["is_entry_signal"] is False
        assert result["symbols"][symbol]["MULTI_DAY"]["ELIA_V3"]["status"] == "WAIT"


def test_v3_requires_fresh_attributed_bid_ask_quote():
    now = 2_000_000_000_000
    result = compare_snapshot(
        {"quotes": {"EURUSD": {"bid": 1.1, "ask": 1.1001, "ts": now - 60_000, "source": "test"}}},
        now,
    )
    item = result["symbols"]["EURUSD"]["SCALP"]["ELIA_V3"]
    assert item["status"] == "WAIT"
    assert item["source_badge"] == "ELIA"
    assert item["live_entry_authorized"] is False


def test_v3_only_consumes_explicitly_closed_validated_candles():
    now = 2_000_000_000_000
    intervals = {"M5": 300_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}
    bars = {}
    for tf, interval in intervals.items():
        rows = []
        price = 1.1
        for i in range(70):
            close = price + 0.00005
            rows.append({
                "ts": now - (70 - i) * interval,
                "open": price,
                "high": close + 0.00003,
                "low": price - 0.00003,
                "close": close,
                "complete": True,
            })
            price = close
        bars[tf] = rows
    snapshot = {
        "quotes": {"EURUSD": {
            "bid": 1.1034, "ask": 1.10345, "ts": now - 1_000, "source": "test-feed"
        }},
        "bars": {"EURUSD": bars},
    }
    result = compare_snapshot(snapshot, now)
    diagnostics = result["symbols"]["EURUSD"]["ELIA_V3_DATA_DIAGNOSTICS"]
    assert set(diagnostics["validated_timeframes"]) == {"M5", "H1", "H4", "D1"}
    assert diagnostics["rejected_timeframes"] == {}
    for mode in ("SCALP", "SWING", "MULTI_DAY"):
        key = "multi_day" if mode == "MULTI_DAY" else mode.lower()
        item = result["symbols"]["EURUSD"][mode]["ELIA_V3"]
        assert item["source_label"] == "Elia"
        assert item["source_color"] == "#168BFF"
        assert item["source_badge"] == "ELIA"
        assert item["live_entry_authorized"] is False
