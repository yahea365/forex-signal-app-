from app.quant_lab.shared_market_snapshot import _shared_quant_snapshot


def test_shared_snapshot_receive_clock_ignores_news_only_cache_refresh():
    market_ts = 1_700_000_000_000
    cache = {
        "updated_at_ms": market_ts + 600_000,
        "snapshot": {
            "now_ms": market_ts,
            "bars": {},
            "quotes": {},
        },
        "report": {},
    }

    snapshot, status = _shared_quant_snapshot(cache)

    assert snapshot is not None
    assert snapshot["received_at_ms"] == market_ts
    assert snapshot["snapshot_id"] == str(market_ts)
    assert status["snapshot_id"] == str(market_ts)
    assert status["last_success_ms"] == market_ts


def test_shared_snapshot_waits_without_trusted_market_clock():
    cache = {
        "updated_at_ms": 1_700_000_600_000,
        "snapshot": {"bars": {}, "quotes": {}},
        "report": {},
    }

    snapshot, status = _shared_quant_snapshot(cache)

    assert snapshot is None
    assert status["state"] == "WAIT"
    assert status["reason"] == "ELIA_QUANT_SHARED_SNAPSHOT_UNAVAILABLE"
