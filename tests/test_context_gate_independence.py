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
    kept, rejected = _apply_macro_context([signal], snapshot)
    assert signal.direction == "SELL"
    assert signal.macro_alignment_score == -1.0
    assert signal.score < 3.0
    assert kept == [signal]
    assert rejected == []
    assert any("با جهت این ستاپ مخالف است" in reason for reason in signal.rationale)


def test_missing_macro_context_does_not_change_technical_score():
    signal = _signal("BUY")
    _apply_macro_context([signal], _snapshot())
    assert signal.score == 3.0
    assert signal.macro_alignment_score is None


from market_context_gate_v1 import evaluate_news_context

def test_valid_high_impact_news_window_is_caution_not_blackout():
    now = 2_000_000_000_000
    for delta in (10 * 60_000, 0, -5 * 60_000):
        news = {
            "status": "clear", "source": "test-calendar",
            "checked_at": now, "coverage_complete": True, "truncated": False,
            "coverage_start_ms": now - 15 * 60_000,
            "coverage_end_ms": now + 6 * 60 * 60_000,
            "events": [{
                "currency": "USD", "impact": "high", "event_at_ms": now + delta,
                "name": "US high-impact release",
            }],
        }
        ok, reason, state = evaluate_news_context(news, "EURUSD", now)
        assert ok is True
        assert state["status"] == "caution"
        assert "قفل زمانی ندارد" in reason


def test_reaction_only_context_never_claims_dxy_or_fundamental_news_alignment():
    signal = _signal("SELL")
    snapshot = MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0801,
        dxy_bias=None, news_bias=None, news_reaction_bias=-1.0,
        data_age_seconds=1.0,
    )
    _apply_macro_context([signal], snapshot)
    context = signal.market_context
    assert context["context_components_used"] == ["واکنش اندازه‌گیری‌شده M5"]
    assert context["dxy_context_used"] is False
    assert context["verified_news_surprise_used"] is False
    assert context["measured_post_release_reaction_used"] is True
    assert context["context_coverage"] == 0.25
    assert signal.macro_alignment_score == 0.25
    assert signal.score == 3.0875
    rationale = " ".join(signal.rationale)
    assert "واکنش اندازه‌گیری‌شده M5" in rationale
    assert "DXY/خبر و واکنش قیمت" not in rationale


def test_dxy_only_context_is_named_without_claiming_news_confirmation():
    signal = _signal("SELL")
    snapshot = MarketSnapshot(
        symbol="EURUSD", bid=1.0800, ask=1.0801,
        dxy_bias=-1.0, news_bias=None, news_reaction_bias=None,
        data_age_seconds=1.0,
    )
    _apply_macro_context([signal], snapshot)
    context = signal.market_context
    assert context["context_components_used"] == ["DXY"]
    assert context["dxy_context_used"] is True
    assert context["verified_news_surprise_used"] is False
    assert context["measured_post_release_reaction_used"] is False
    assert context["context_coverage"] == 0.35
    assert signal.macro_alignment_score == 0.35
    rationale = " ".join(signal.rationale)
    assert "DXY" in rationale
    assert "غافلگیری بنیادی خبر" not in rationale
