from __future__ import annotations

from app.elia_ai_engine_v3 import MarketSnapshot, _quality


def market(symbol="EURUSD", bid=1.10000, ask=1.10005, age=120.0, news_risk=1.0):
    return MarketSnapshot(symbol=symbol, bid=bid, ask=ask, data_age_seconds=age,
                          news_risk=news_risk, event_minutes=2)


def test_news_risk_never_hard_blocks():
    ok, reasons = _quality(market(news_risk=1.0))
    assert ok is True
    assert reasons == []


def test_quote_age_up_to_one_hour_is_accepted():
    ok, reasons = _quality(market(age=3599.0))
    assert ok is True
    assert reasons == []


def test_quote_older_than_one_hour_is_blocked():
    ok, reasons = _quality(market(age=3601.0))
    assert ok is False
    assert any("یک ساعت" in reason for reason in reasons)


def test_pair_specific_catastrophic_spread_thresholds():
    # EURUSD: 5 x 0.8 pips = 4 pips; 5 pips is catastrophic.
    ok, reasons = _quality(market(bid=1.10000, ask=1.10050))
    assert ok is False
    assert any("اسپرد بحرانی" in reason for reason in reasons)

    # USDJPY: 5 x 0.9 pips = 4.5 pips; 4 pips remains acceptable.
    ok, reasons = _quality(market(symbol="USDJPY", bid=150.000, ask=150.040))
    assert ok is True
    assert reasons == []


def test_non_finite_or_crossed_quote_is_blocked():
    ok, reasons = _quality(market(bid=1.1, ask=1.1))
    assert ok is False
    assert reasons
