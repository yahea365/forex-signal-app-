from __future__ import annotations

from news_signal_context_v1 import build_news_signal_context


def _bar(ts, op, high, low, close):
    return {"ts": ts, "open": op, "high": high, "low": low,
            "close": close, "complete": True}


def test_high_impact_upcoming_event_gets_pre_news_advisory():
    now = 2_000_000_000_000
    event_at = now + 5 * 60_000
    bars = []
    start = now - 30 * 60_000
    for i in range(6):
        price = 1.10 + i * 0.0001
        bars.append(_bar(start + i * 5 * 60_000, price, price + 0.0002,
                         price - 0.00005, price + 0.0001))
    result = build_news_signal_context(
        {"source": "test", "events": [{"currency": "EUR", "impact": "high",
         "event_at_ms": event_at, "name": "Test event"}]},
        "EURUSD", {"M5": bars}, now
    )
    event = result["events"][0]
    assert event["pre_news_bias"]["state"] == "READY"
    assert event["pre_news_bias"]["advisory_only"] is True
    assert event["post_news_scalp"]["state"] == "NOT_RELEASED"
    assert result["blocks_signals"] is False


def test_post_news_spike_phase_never_allows_entry_in_first_ten_minutes():
    event_at = 2_000_000_000_000
    now = event_at + 7 * 60_000
    bars = [
        _bar(event_at, 1.10, 1.102, 1.099, 1.101),
        _bar(event_at + 5 * 60_000, 1.101, 1.1015, 1.100, 1.1005),
    ]
    result = build_news_signal_context(
        {"source": "test", "events": [{"currency": "USD", "impact": "high",
         "event_at_ms": event_at, "name": "Test event"}]},
        "EURUSD", {"M5": bars}, now
    )
    post = result["events"][0]["post_news_scalp"]
    assert post["state"] == "SPIKE_PHASE"
    assert post["entry_allowed"] is False
    assert post["advisory_only"] is True
    assert result["blocks_signals"] is False
