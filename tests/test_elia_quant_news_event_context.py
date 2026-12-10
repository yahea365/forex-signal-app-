# ELIA QUANT 1.3.2 regression coverage for news alerts, post-release context, and reminder timing; final CI trigger.
from news_signal_context_v1 import build_news_signal_context


def _event(minutes, impact="high"):
    return {
        "name": "US CPI",
        "currency": "USD",
        "impact": impact,
        "event_at_ms": 10_000_000 + minutes * 60_000,
    }


def test_upcoming_high_impact_news_exposes_alert_milestone_and_tehran_timezone():
    now = 10_000_000
    result = build_news_signal_context(
        {"source": "test-calendar", "timestamp_ms": now, "events": [_event(25)]},
        "EURUSD", {"M5": []}, now,
    )
    assert result["blocks_signals"] is False
    assert result["display_timezone"] == "Asia/Tehran"
    assert result["upcoming_alerts"][0]["milestone"] == "30m"
    assert result["events"][0]["impact"] == "high"


def test_news_milestone_selects_the_nearest_remaining_reminder():
    now = 10_000_000
    result = build_news_signal_context(
        {"events": [_event(4)]}, "EURUSD", {"M5": []}, now
    )
    assert [x["milestone"] for x in result["upcoming_alerts"]] == ["5m"]


def test_news_context_never_blocks_signals_when_calendar_is_missing():
    result = build_news_signal_context({}, "GBPUSD", {}, 10_000_000)
    assert result["state"] == "UNAVAILABLE"
    assert result["blocks_signals"] is False
    assert result["affects_signal_score"] is False


def test_irrelevant_currency_event_is_not_attached_to_pair():
    result = build_news_signal_context(
        {"events": [{**_event(-10), "currency": "EUR"}]}, "GBPUSD", {"M5": []}, 10_000_000
    )
    assert result["events"] == []
