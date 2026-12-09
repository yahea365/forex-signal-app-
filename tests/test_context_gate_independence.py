from app.elia_ai_engine_v3 import (
    MarketSnapshot, Signal, _apply_macro_context, _quality,
)


def _snapshot(event_minutes=None, news_risk=0.0, dxy_bias=None):
    return MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0801,
        event_minutes=event_minutes, news_risk=news_risk,
        dxy_bias=dxy_bias, data_age_seconds=1.0, source="test",
    )


def test_high_impact_event_window_is_context_not_blanket_blackout():
    for minutes in (30, 15, 5, 0, -5, -15):
        ok, reasons = _quality(_snapshot(event_minutes=minutes, news_risk=1.0))
        assert ok
        assert reasons == []


def test_spread_and_stale_quote_still_block_even_during_news_context():
    stale = MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0804,
        event_minutes=0, news_risk=1.0,
        data_age_seconds=120.0, source="test",
    )
    ok, reasons = _quality(stale)
    assert not ok
    assert any("قدیمی" in reason for reason in reasons)
    assert any("اسپرد" in reason for reason in reasons)


def _signal(direction="BUY"):
    return Signal(
        symbol="EURUSD", engine="SCALP", direction=direction,
        entry=1.0801, stop_loss=1.0795, take_profits=[1.0810],
        expires_minutes=15, score=3.0, confidence_label="test",
        aligned_with_macro_trend=None, rationale=["local M5 setup"],
        invalidation="structure break", alternative_scenario="opposite setup",
        cost_pips=0.5,
    )


def test_dxy_and_verified_news_bias_increase_aligned_signal_score():
    signal = _signal("BUY")
    snapshot = MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0801,
        dxy_bias=1.0, news_bias=1.0, news_reaction_bias=1.0,
        data_age_seconds=1.0,
    )
    _apply_macro_context([signal], snapshot)
    assert signal.macro_alignment_score == 1.0
    assert signal.score > 3.0
    assert any("هم‌سو" in reason for reason in signal.rationale)


def test_countertrend_pullback_signal_is_retained_but_flagged():
    # A short scalp can remain valid during a broader bullish post-news move;
    # macro context warns/discounts it rather than deleting the setup.
    signal = _signal("SELL")
    snapshot = MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0801,
        dxy_bias=1.0, news_bias=1.0, news_reaction_bias=1.0,
        data_age_seconds=1.0,
    )
    _apply_macro_context([signal], snapshot)
    assert signal.direction == "SELL"
    assert signal.macro_alignment_score == -1.0
    assert signal.score < 3.0
    assert any("اصلاح کوتاه‌مدت" in reason for reason in signal.rationale)


def test_missing_macro_context_does_not_change_technical_score():
    signal = _signal("BUY")
    _apply_macro_context([signal], _snapshot())
    assert signal.score == 3.0
    assert signal.macro_alignment_score is None
