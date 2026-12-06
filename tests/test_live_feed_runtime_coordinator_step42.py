import pytest

from feed_reconnect_policy_step41 import FeedReconnectPolicy, ReconnectConfig
from live_feed_health_step38 import LiveFeedHealthMonitor
from live_feed_runtime_coordinator_step42 import LiveFeedRuntimeCoordinator
from live_feed_contract_step39 import SessionState


class Clock:
    def __init__(self, value=1_000_000):
        self.value = value

    def __call__(self):
        return self.value


def observations(ts, received, connected=True):
    return [
        {"symbol": "EURUSD", "source": "source_a", "source_timestamp_utc_ms": ts,
         "received_at_utc_ms": received, "connected": connected, "bid": 1.1000, "ask": 1.1002},
        {"symbol": "EURUSD", "source": "source_b", "source_timestamp_utc_ms": ts,
         "received_at_utc_ms": received, "connected": connected, "bid": 1.1000, "ask": 1.1002},
    ]


def make_runtime(clock):
    policy = FeedReconnectPolicy(ReconnectConfig(base_delay_ms=100, max_delay_ms=500,
                                                  jitter_fraction=0, stable_reset_ms=1_000),
                                 random_fn=lambda: 0.5)
    return LiveFeedRuntimeCoordinator(symbol="eurusd", reconnect_policy=policy,
                                      health_monitor=LiveFeedHealthMonitor(), clock_ms=clock)


def test_runtime_starts_wait_and_never_authorizes_signal():
    clock = Clock()
    runtime = make_runtime(clock)
    result = runtime.evaluate(session_state=SessionState.OPEN,
                              independent_observations=observations(clock.value, clock.value))
    assert result["status"] == "WAIT"
    assert result["signal_eligible"] is False
    assert result["execution_enabled"] is False


def test_heartbeat_requires_explicit_transport_connection():
    runtime = make_runtime(Clock())
    with pytest.raises(RuntimeError):
        runtime.heartbeat()


def test_connection_and_heartbeat_alone_do_not_make_feed_ready():
    clock = Clock()
    runtime = make_runtime(clock)
    runtime.transport_connected()
    runtime.heartbeat()
    result = runtime.evaluate(session_state=SessionState.OPEN)
    assert result["lifecycle"]["status"] == "DEGRADED"
    assert result["quote_health"]["status"] == "WAIT"
    assert result["status"] == "WAIT"


def test_two_source_health_and_lifecycle_must_both_pass():
    clock = Clock()
    runtime = make_runtime(clock)
    runtime.transport_connected()
    runtime.heartbeat()
    runtime.quote({"ts": clock.value, "bid": 1.1000, "ask": 1.1002})
    result = runtime.evaluate(session_state=SessionState.OPEN,
                              independent_observations=observations(clock.value, clock.value))
    assert result["lifecycle"]["status"] == "CONNECTED"
    assert result["quote_health"]["status"] == "HEALTHY"
    assert result["status"] == "HEALTHY"
    assert result["signal_eligible"] is False


def test_transport_failure_disconnects_and_returns_bounded_retry():
    runtime = make_runtime(Clock())
    runtime.transport_connected()
    result = runtime.transport_failed(retryable=True)
    assert result["transport_connected"] is False
    assert result["retry"]["retry"] is True
    assert result["retry"]["delay_ms"] == 100
    status = runtime.evaluate(session_state=SessionState.OPEN)
    assert status["status"] == "WAIT"
    assert status["lifecycle"]["status"] == "DISCONNECTED"


def test_non_retryable_failure_does_not_consume_retry_attempt():
    runtime = make_runtime(Clock())
    result = runtime.transport_failed(retryable=False)
    assert result["retry"]["retry"] is False
    assert runtime.reconnect_policy.snapshot()["consecutive_failures"] == 0


def test_recovery_requires_heartbeat_and_independent_quote_health_again():
    clock = Clock()
    runtime = make_runtime(clock)
    runtime.transport_connected()
    runtime.heartbeat()
    runtime.transport_failed()
    runtime.transport_connected()
    # No heartbeat after reconnect: must remain WAIT.
    result = runtime.evaluate(session_state=SessionState.OPEN,
                              independent_observations=observations(clock.value, clock.value))
    assert result["status"] == "WAIT"
    runtime.heartbeat()
    runtime.quote({"ts": clock.value, "bid": 1.1000, "ask": 1.1002})
    result = runtime.evaluate(session_state=SessionState.OPEN,
                              independent_observations=observations(clock.value, clock.value))
    assert result["status"] == "HEALTHY"


def test_stable_connection_resets_retry_streak_only_after_threshold():
    clock = Clock()
    runtime = make_runtime(clock)
    runtime.transport_failed()
    assert runtime.reconnect_policy.snapshot()["consecutive_failures"] == 1
    runtime.transport_connected()
    clock.value += 999
    runtime.evaluate()
    assert runtime.reconnect_policy.snapshot()["consecutive_failures"] == 1
    clock.value += 1
    runtime.evaluate()
    assert runtime.reconnect_policy.snapshot()["consecutive_failures"] == 0


def test_unknown_session_never_passes_lifecycle():
    clock = Clock()
    runtime = make_runtime(clock)
    runtime.transport_connected()
    runtime.heartbeat()
    result = runtime.evaluate(independent_observations=observations(clock.value, clock.value))
    assert result["status"] == "WAIT"
    assert result["lifecycle"]["status"] == "WAIT"
