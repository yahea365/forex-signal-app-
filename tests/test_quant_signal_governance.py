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
