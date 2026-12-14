from app.elia_ai_engine_v3 import MarketSnapshot, _quality
from app.quant_lab.market_bridge import _revalidate_snapshot_quotes
from app.quant_lab.api import _attach_quality_diagnostics


def test_future_quote_age_is_rejected_by_signal_quality_gate():
    market = MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0801,
        data_age_seconds=-0.5, source="BiQuote:test",
    )
    accepted, reasons = _quality(market)
    assert accepted is False
    assert "زمان قیمت در آینده است" in reasons


def test_quote_snapshot_finalization_removes_stale_future_and_invalid_quotes():
    now = 1_800_000_000_000
    snapshot = {"quotes": {
        "EURUSD": {"bid": 1.0800, "ask": 1.0801, "ts": now - 1_000, "source": "BiQuote:test"},
        "GBPUSD": {"bid": 1.2700, "ask": 1.2701, "ts": now - 100_000, "source": "BiQuote:test"},
        "USDJPY": {"bid": 150.0, "ask": 150.0, "ts": now - 1_000, "source": "BiQuote:test"},
        "AUDUSD": {"bid": 0.6500, "ask": 0.6501, "ts": now + 1_000, "source": "BiQuote:test"},
    }}
    report = {"quotes": {}}
    fresh = _revalidate_snapshot_quotes(snapshot, report, now)
    assert fresh == 1
    assert set(snapshot["quotes"]) == {"EURUSD"}
    assert report["quotes"]["EURUSD"]["state"] == "FRESH"
    assert report["quotes"]["GBPUSD"]["reason"] == "QUOTE_EXPIRED_DURING_SNAPSHOT_BUILD"
    assert report["quotes"]["USDJPY"]["reason"] == "INVALID_BID_ASK"
    assert report["quotes"]["AUDUSD"]["reason"] == "FUTURE_OR_INVALID_QUOTE_TIMESTAMP"


def test_signal_timestamp_is_refreshed_for_each_analysis_run(monkeypatch):
    import app.quant_lab.api as quant_api

    monkeypatch.setattr(quant_api.time, "time", lambda: 1_800_000_000.0)
    analysis = {"symbols": {"EURUSD": {"signals": [
        {"created_ms": 1_700_000_000_000, "score": 4.0}
    ]}}}
    result = _attach_quality_diagnostics(analysis)
    assert result["generated_at_ms"] == 1_800_000_000_000
    assert result["symbols"]["EURUSD"]["signals"][0]["created_ms"] == 1_800_000_000_000
