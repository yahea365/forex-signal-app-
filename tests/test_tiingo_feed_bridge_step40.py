import pytest
from tiingo_feed_bridge_step40 import TiingoFeedBridge
from live_feed_contract_step39 import SessionState


class Clock:
    def __init__(self, value=1000): self.value = value
    def __call__(self): return self.value


def quote(ts=950, bid=1.1, ask=1.1002):
    return {"ts": ts, "bid": bid, "ask": ask, "source": "Tiingo FX WebSocket"}


def test_quote_is_normalized_and_evaluated_without_fabricated_heartbeat():
    clock = Clock(1000)
    bridge = TiingoFeedBridge(clock_ms=clock)
    accepted = bridge.on_quote("EURUSD", quote())
    assert accepted["accepted"] is True
    result = bridge.evaluate(symbol="EURUSD", session_state=SessionState.OPEN)
    assert result["status"] == "WAIT"
    assert result["reason"] == "HEARTBEAT_NOT_YET_OBSERVED"
    assert result["signal_eligible"] is False


def test_connection_transitions_are_recorded_once():
    bridge = TiingoFeedBridge(clock_ms=Clock())
    assert bridge.observe_connection(True, symbol="EURUSD")["accepted"] is True
    assert bridge.observe_connection(True, symbol="EURUSD") is None
    assert bridge.observe_connection(False, symbol="EURUSD")["accepted"] is True
    result = bridge.evaluate(symbol="EURUSD", session_state=SessionState.OPEN)
    assert result["status"] == "DISCONNECTED"
    assert result["execution_enabled"] is False


def test_invalid_quote_rejected_by_shared_contract():
    bridge = TiingoFeedBridge(clock_ms=Clock())
    with pytest.raises(ValueError):
        bridge.on_quote("EURUSD", quote(bid=1.2, ask=1.1))


def test_event_audit_does_not_expose_api_token():
    bridge = TiingoFeedBridge(clock_ms=Clock())
    bridge.on_quote("GBPUSD", quote())
    assert "token" not in str(bridge.recent_events()).lower()


def test_unknown_session_remains_wait_even_after_connection():
    bridge = TiingoFeedBridge(clock_ms=Clock())
    bridge.observe_connection(True, symbol="GBPUSD")
    result = bridge.evaluate(symbol="GBPUSD")
    assert result["status"] == "WAIT"
    assert result["reason"] == "HEARTBEAT_NOT_YET_OBSERVED"
