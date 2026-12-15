from app.quant_lab.elia98.router import _shared_quant_snapshot


def ready_cache():
    bars = [{"ts": 1_000_000 + i * 300_000, "open": 1.1, "high": 1.2,
             "low": 1.0, "close": 1.15, "complete": True} for i in range(60)]
    pair_bars = {
        symbol: {frame: list(bars) for frame in ("M5", "M15", "H1", "H4", "D1")}
        for symbol in ("EURUSD", "GBPUSD")
    }
    snapshot = {
        "bars": {**pair_bars, "USDJPY": {"M5": bars}},
        "quotes": {
            "EURUSD": {"bid": 1.1, "ask": 1.1001, "ts": 2_000_000},
            "GBPUSD": {"bid": 1.2, "ask": 1.2001, "ts": 2_000_000},
            "USDJPY": {"bid": 150.0, "ask": 150.01, "ts": 2_000_000},
        },
        "dxy": {"status": "FRESH", "ts": 1_999_000, "value": 100.2},
        "news": {"status": "available", "events": []},
        "now_ms": 2_000_100,
    }
    report = {
        "candles": {},
        "quotes": {
            "EURUSD": {"state": "FRESH"},
            "GBPUSD": {"state": "FRESH"},
            "USDJPY": {"state": "FRESH"},
        },
        "context": {"dxy": {"state": "FRESH"}, "news": {"state": "ADVISORY_COMPLETE"}},
    }
    return {"snapshot": snapshot, "report": report, "updated_at_ms": 2_000_200}


def test_elia98_reads_only_shared_quant_pair_data_and_context():
    normalized, status = _shared_quant_snapshot(ready_cache())
    assert normalized is not None
    assert normalized["provider"] == "ELIA_QUANT_SHARED_READ_ONLY"
    assert normalized["data_valid"] is True
    assert set(normalized["quotes"]) == {"EURUSD", "GBPUSD"}
    assert set(normalized["bars"]) == {"EURUSD", "GBPUSD"}
    assert normalized["dxy"]["value"] == 100.2
    assert normalized["news"]["status"] == "available"
    assert normalized["received_at_ms"] == 2_000_200
    assert normalized["execution_enabled"] is False
    assert status["state"] == "READY"


def test_elia98_shared_cache_missing_data_fails_closed():
    normalized, status = _shared_quant_snapshot({"snapshot": None, "report": None})
    assert normalized is None
    assert status["state"] == "WAIT"
    assert status["execution_enabled"] is False


def test_elia98_shared_cache_partial_quotes_or_candles_is_not_ready():
    cache = ready_cache()
    cache["report"]["quotes"]["GBPUSD"]["state"] = "UNAVAILABLE"
    normalized, status = _shared_quant_snapshot(cache)
    assert normalized is not None
    assert normalized["data_valid"] is False
    assert status["state"] == "PARTIAL"


def test_shared_snapshot_reports_exact_missing_candle_frames():
    cache = ready_cache()
    cache["snapshot"]["bars"]["EURUSD"]["H4"] = cache["snapshot"]["bars"]["EURUSD"]["H4"][:17]
    normalized, status = _shared_quant_snapshot(cache)
    assert normalized is not None
    assert normalized["data_valid"] is False
    validation = status["validation"]["pairs"]["EURUSD"]
    assert validation["frame_counts"]["H4"] == 17
    assert validation["missing_or_short_frames"] == ["H4"]
    assert "EURUSD:H4_CANDLES_17_OF_60" in status["reason"]
