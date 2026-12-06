import pytest
from live_feed_contract_step39 import (
    EventType, FeedEvent, FeedLifecycleMonitor, FeedLifecycleThresholds, SessionState,
)


def event(kind=EventType.HEARTBEAT, *, connected=True, received=1000, sequence=None):
    return FeedEvent("1.0", f"e-{received}", "provider-a", "EURUSD", kind,
                     received, received, connected,
                     1.1000 if kind is EventType.QUOTE else None,
                     1.1002 if kind is EventType.QUOTE else None, sequence)


def test_event_contract_serializes_enum():
    assert event().to_dict()["event_type"] == "HEARTBEAT"


def test_rejects_bad_schema():
    with pytest.raises(ValueError):
        FeedEvent("9", "e", "p", "EURUSD", EventType.HEARTBEAT, 1, 1, True).validate()


def test_rejects_invalid_quote():
    bad = FeedEvent("1.0", "e", "p", "EURUSD", EventType.QUOTE, 1, 1, True, 1.2, 1.1)
    with pytest.raises(ValueError):
        bad.validate()


def test_no_heartbeat_means_wait():
    result = FeedLifecycleMonitor().evaluate(provider="p", symbol="EURUSD", now_utc_ms=1000)
    assert result["status"] == "WAIT"


def test_fresh_heartbeat_and_open_session_connected():
    monitor = FeedLifecycleMonitor()
    monitor.ingest(event(kind=EventType.QUOTE, received=900))
    monitor.ingest(event(received=1000))
    assert monitor.evaluate(provider="provider-a", symbol="EURUSD", now_utc_ms=2000,
                            session_state=SessionState.OPEN)["status"] == "CONNECTED"


def test_explicit_closed_session_is_not_feed_failure():
    monitor = FeedLifecycleMonitor()
    monitor.ingest(event())
    assert monitor.evaluate(provider="provider-a", symbol="EURUSD", now_utc_ms=2000,
                            session_state=SessionState.CLOSED)["status"] == "MARKET_CLOSED"


def test_open_session_stale_heartbeat_times_out():
    monitor = FeedLifecycleMonitor(FeedLifecycleThresholds(heartbeat_timeout_ms=500, max_event_age_ms=1000))
    monitor.ingest(event())
    assert monitor.evaluate(provider="provider-a", symbol="EURUSD", now_utc_ms=2000,
                            session_state=SessionState.OPEN)["status"] == "DISCONNECTED"


def test_open_session_recent_heartbeat_but_old_event_degraded():
    monitor = FeedLifecycleMonitor(FeedLifecycleThresholds(heartbeat_timeout_ms=5000, max_event_age_ms=500))
    monitor.ingest(event(kind=EventType.QUOTE, received=1000))
    monitor.ingest(event(kind=EventType.HEARTBEAT, received=1800))
    assert monitor.evaluate(provider="provider-a", symbol="EURUSD", now_utc_ms=2000,
                            session_state=SessionState.OPEN)["status"] == "DEGRADED"


def test_explicit_disconnect_wins_over_closed_session():
    monitor = FeedLifecycleMonitor()
    monitor.ingest(event(kind=EventType.CONNECTION, connected=False))
    assert monitor.evaluate(provider="provider-a", symbol="EURUSD", now_utc_ms=2000,
                            session_state=SessionState.CLOSED)["status"] == "DISCONNECTED"


def test_rejects_receipt_time_regression():
    monitor = FeedLifecycleMonitor()
    monitor.ingest(event(received=2000))
    with pytest.raises(ValueError):
        monitor.ingest(event(received=1000))


def test_sequence_regression_warns():
    monitor = FeedLifecycleMonitor()
    monitor.ingest(event(received=1000, sequence=4))
    result = monitor.ingest(event(received=1100, sequence=3))
    assert "SEQUENCE_NOT_INCREASING" in result["warnings"]


def test_unknown_session_never_claims_connected():
    monitor = FeedLifecycleMonitor()
    monitor.ingest(event())
    assert monitor.evaluate(provider="provider-a", symbol="EURUSD", now_utc_ms=1100,
                            session_state=SessionState.UNKNOWN)["status"] == "WAIT"


def test_never_authorizes_signal_or_execution():
    monitor = FeedLifecycleMonitor()
    monitor.ingest(event())
    result = monitor.evaluate(provider="provider-a", symbol="EURUSD", now_utc_ms=1100,
                              session_state=SessionState.OPEN)
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False
