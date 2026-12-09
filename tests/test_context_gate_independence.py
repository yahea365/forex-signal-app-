from app.elia_ai_engine_v3 import MarketSnapshot, _quality


def _snapshot(event_minutes=None, news_risk=0.0):
    return MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0801,
        event_minutes=event_minutes, news_risk=news_risk,
        data_age_seconds=1.0, source="test",
    )


def test_missing_calendar_context_does_not_block_technical_quality_gate():
    ok, reasons = _quality(_snapshot(event_minutes=None, news_risk=1.0))
    assert ok
    assert reasons == []


def test_verified_high_impact_event_blocks_30_minutes_before():
    ok, reasons = _quality(_snapshot(event_minutes=30, news_risk=1.0))
    assert not ok
    assert any("خبر پراثر" in reason for reason in reasons)


def test_verified_high_impact_event_blocks_15_minutes_after():
    ok, reasons = _quality(_snapshot(event_minutes=-15, news_risk=1.0))
    assert not ok
    assert any("خبر پراثر" in reason for reason in reasons)


def test_event_outside_high_impact_window_does_not_block():
    for minutes in (31, -16):
        ok, reasons = _quality(_snapshot(event_minutes=minutes, news_risk=1.0))
        assert ok
        assert reasons == []
