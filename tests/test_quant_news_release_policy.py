from market_context_gate_v1 import evaluate_news_context


def _calendar(now, event_at):
    return {
        "status": "clear",
        "source": "test-calendar",
        "checked_at": now - 1_000,
        "coverage_complete": True,
        "truncated": False,
        "coverage_start_ms": now - 30 * 60_000,
        "coverage_end_ms": now + 7 * 60 * 60_000,
        "events": [{
            "name": "Policy decision", "currency": "USD", "impact": "high",
            "event_at_ms": event_at, "all_day": False,
        }],
    }


def test_high_impact_pre_release_is_watch_only_not_a_blackout():
    now = 1_700_000_000_000
    ok, reason, state = evaluate_news_context(
        _calendar(now, now + 10 * 60_000), "EURUSD", now
    )
    assert ok is True
    assert state["status"] == "pre_release_watch"
    assert state["pre_release_block_enabled"] is False
    assert "توقف پیش از انتشار" in reason


def test_recent_release_is_observation_state_for_adapter_confirmation():
    now = 1_700_000_000_000
    ok, _, state = evaluate_news_context(
        _calendar(now, now - 5 * 60_000), "GBPUSD", now
    )
    assert ok is True
    assert state["status"] == "post_release_observation"
    assert len(state["post_release_events"]) == 1


def test_incomplete_calendar_still_fails_closed():
    now = 1_700_000_000_000
    calendar = _calendar(now, now + 10 * 60_000)
    calendar["coverage_complete"] = False
    ok, _, state = evaluate_news_context(calendar, "EURUSD", now)
    assert ok is False
    assert state["status"] == "unknown"
