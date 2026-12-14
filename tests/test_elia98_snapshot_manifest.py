import pytest

from app.quant_lab.elia98.snapshot_manifest import manifest_from_snapshot


def base_snapshot():
    return {
        "provider": "BiQuote",
        "received_at_ms": 5_000_000,
        "quotes": {
            "EURUSD": {"ts": 1_999_000, "bid": 1.1, "ask": 1.1001, "source": "BiQuote:spot"},
        },
        "bars": {
            "EURUSD": {
                "M5": [{"ts": 1_500_000, "open": 1.1, "high": 1.2,
                        "low": 1.0, "close": 1.15, "complete": True}],
            },
        },
        "dxy": {
            "ts": 1_998_000, "value": 100.2, "source": "BiQuote:DXY",
            "bars": [{"ts": 1_000_000, "open": 100.0, "high": 101.0,
                      "low": 99.0, "close": 100.5}],
        },
        "news": {"events": [
            {"id": "n1", "currency": "USD", "event_at_ms": 5_500_000,
             "source": "BiQuote calendar", "impact": "high"},
            {"id": "n2", "currency": "EUR", "event_at_ms": None,
             "source": "BiQuote calendar"},
        ]},
    }


def build(snapshot):
    return manifest_from_snapshot(
        snapshot, asset="EURUSD", horizon="SCALP",
        policy_version="p1", data_adapter_version="d1", feature_version="f1",
    )


def test_snapshot_manifest_uses_receipt_time_as_availability():
    manifest = build(base_snapshot())
    assert manifest.decision_ts_ms == 5_000_000
    assert all(r.available_ts_ms == 5_000_000 for r in manifest.records)


def test_candle_event_time_is_close_not_open():
    manifest = build(base_snapshot())
    candle = next(r for r in manifest.records if r.instrument == "EURUSD:M5")
    assert candle.event_ts_ms == 1_800_000


def test_future_scheduled_news_is_preserved_if_snapshot_known():
    manifest = build(base_snapshot())
    news = next(r for r in manifest.records if r.kind == "news")
    assert news.event_ts_ms == 5_500_000
    assert news.available_ts_ms == 5_000_000


def test_news_without_exact_time_is_not_guessed():
    manifest = build(base_snapshot())
    assert len([r for r in manifest.records if r.kind == "news"]) == 1


def test_snapshot_without_market_records_fails_closed():
    snapshot = {"provider": "BiQuote", "received_at_ms": 2_000_000}
    with pytest.raises(ValueError, match="MANIFEST_RECORDS_REQUIRED"):
        build(snapshot)


def test_snapshot_input_is_not_mutated():
    snapshot = base_snapshot()
    before = repr(snapshot)
    build(snapshot)
    assert repr(snapshot) == before


def test_dxy_h1_candles_are_manifested_at_close_time():
    manifest = build(base_snapshot())
    dxy_bar = next(r for r in manifest.records if r.instrument == "DXY:H1")
    assert dxy_bar.event_ts_ms == 4_600_000
    assert dxy_bar.kind == "candle"
