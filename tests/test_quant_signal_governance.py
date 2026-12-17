from datetime import datetime, timezone
from types import SimpleNamespace

from app.quant_lab.signal_governance import (
    assess_signal, classify_signal_clusters, ewma_return_volatility,
    session_weight, unresolved_high_impact_news,
)


def test_rollover_session_has_zero_scalp_weight():
    now = int(datetime(2026, 12, 10, 21, 30, tzinfo=timezone.utc).timestamp() * 1000)
    weight, name = session_weight(now)
    assert weight == 0.0
    assert name == "ROLLOVER"


def test_ewma_uses_log_return_variance_and_is_finite():
    sigma = ewma_return_volatility([1.0, 1.001, 1.0005, 1.002, 1.0015])
    assert sigma is not None
    assert 0 < sigma < 0.01


def test_unresolved_high_impact_release_is_reported_for_full_scalp_window():
    now = 1_800_000_000_000
    news = {"events": [{
        "currency": "USD", "impact": "high", "name": "Treasury auction",
        "event_at_ms": now - 25 * 60_000, "actual": None, "forecast": 4.1,
        "reaction": {"status": "pending"},
    }]}
    rows = unresolved_high_impact_news(news, "EURUSD", now, 60)
    assert len(rows) == 1
    assert rows[0]["minutes_since_release"] == 25


def test_six_timeframe_renderings_can_be_counted_as_one_thesis_and_hedge():
    signals = [
        {"direction": "BUY", "cycle": "SCALP", "entry": 1.07929},
        {"direction": "SELL", "cycle": "SWING", "entry": 1.07924},
        {"direction": "SELL", "cycle": "MULTI_DAY", "entry": 1.07924},
    ]
    report = classify_signal_clusters(signals, spread_pips=0.5)
    assert report["rendered_signal_count"] == 3
    assert report["independent_thesis_count"] == 2
    assert report["self_hedge_within_spread"] is True


def test_governance_is_shadow_only_and_flags_news_session_and_mtf():
    now = int(datetime(2026, 12, 10, 21, 30, tzinfo=timezone.utc).timestamp() * 1000)
    bars = {tf: [SimpleNamespace(close=1.1 - i * 0.0001) for i in range(60)]
            for tf in ("M5", "M15", "H1", "H4")}
    news = {"events": [{
        "currency": "USD", "impact": "high", "event_at_ms": now - 25 * 60_000,
        "actual": None, "forecast": 4.1, "reaction": {"status": "pending"},
    }]}
    signal = {"cycle": "SCALP", "direction": "BUY", "entry": 1.08,
              "stop_loss": 1.0795, "uncertainty": 0.2}
    result = assess_signal(signal, bars, news, "EURUSD", now, 1.0)
    assert result["mode"] == "SHADOW_ONLY"
    assert result["execution_enabled"] is False
    assert "LOW_LIQUIDITY_SESSION" in result["warnings"]
    assert "UNRESOLVED_HIGH_IMPACT_RELEASE" in result["warnings"]
    assert "STRONG_MTF_OPPOSITION" in result["warnings"]



def test_session_weight_tracks_new_york_rollover_across_dst():
    # 16:30 New York is rollover in both winter and summer UTC offsets.
    winter = int(datetime(2026, 1, 15, 21, 30, tzinfo=timezone.utc).timestamp() * 1000)
    summer = int(datetime(2026, 7, 15, 20, 30, tzinfo=timezone.utc).timestamp() * 1000)
    assert session_weight(winter) == (0.0, "ROLLOVER")
    assert session_weight(summer) == (0.0, "ROLLOVER")


def test_market_quality_reports_spread_atr_coverage_and_real_tick_volume_only():
    now = int(datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc).timestamp() * 1000)
    m5 = [SimpleNamespace(
        open=1.1000, high=1.1010, low=1.0990, close=1.1000,
        volume=100 + i, time=str(now - (19-i) * 300_000),
    ) for i in range(20)]
    bars = {"M5": m5, "M15": m5[:10], "H1": m5[:8], "H4": m5[:4], "D1": []}
    signal = {"cycle": "SCALP", "direction": "BUY", "entry": 1.1000,
              "stop_loss": 1.0990, "uncertainty": 0.2}
    result = assess_signal(signal, bars, {}, "EURUSD", now, 1.0)
    quality = result["market_quality"]
    assert quality["spread_pips"] == 1.0
    assert quality["m5_atr_pips"] is not None
    assert quality["spread_to_m5_atr"] is not None
    assert quality["closed_bar_coverage"]["M5"] == 20
    assert quality["tick_volume_proxy"]["state"] == "AVAILABLE_TICK_VOLUME_PROXY"
    assert quality["tick_volume_proxy"]["is_centralized_fx_volume"] is False
    assert quality["policy"] == "DIAGNOSTIC_ONLY_NO_SYNTHETIC_LIQUIDITY_NO_DIRECTIONAL_VETO"


def test_market_quality_does_not_invent_missing_volume():
    now = int(datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc).timestamp() * 1000)
    bars = {"M5": [SimpleNamespace(open=1.1, high=1.101, low=1.099, close=1.1)
                   for _ in range(20)]}
    signal = {"cycle": "SCALP", "direction": "BUY", "entry": 1.1,
              "stop_loss": 1.099}
    result = assess_signal(signal, bars, {}, "EURUSD", now, 0.8)
    volume = result["market_quality"]["tick_volume_proxy"]
    assert volume["state"] == "UNAVAILABLE_OR_INSUFFICIENT"
    assert volume["samples"] == 0


def test_upcoming_high_impact_news_is_visible_advisory_for_relevant_pair():
    from app.quant_lab.signal_governance import upcoming_high_impact_news
    now = 1_800_000_000_000
    news = {"events": [
        {"currency": "USD", "impact": "high", "name": "US CPI",
         "event_at_ms": now + 15 * 60_000},
        {"currency": "JPY", "impact": "high", "name": "Japan CPI",
         "event_at_ms": now + 20 * 60_000},
        {"currency": "GBP", "impact": "medium", "name": "UK PMI",
         "event_at_ms": now + 10 * 60_000},
    ]}
    rows = upcoming_high_impact_news(news, "EURUSD", now, 30)
    assert len(rows) == 1
    assert rows[0]["name"] == "US CPI"
    assert rows[0]["minutes_until_release"] == 15.0


def test_upcoming_news_warning_does_not_change_signal_direction():
    now = 1_800_000_000_000
    news = {"events": [{"currency": "USD", "impact": "high",
                        "event_at_ms": now + 10 * 60_000}]}
    signal = {"cycle": "SCALP", "direction": "BUY", "entry": 1.1,
              "stop_loss": 1.099, "take_profits": [1.102], "uncertainty": .2}
    bars = {"M5": [], "M15": [], "H1": [], "H4": []}
    result = assess_signal(signal, bars, news, "EURUSD", now, .8)
    assert "HIGH_IMPACT_NEWS_UPCOMING_REVIEW" in result["warnings"]
    assert result["mode"] == "SHADOW_ONLY"
    assert result["execution_enabled"] is False
