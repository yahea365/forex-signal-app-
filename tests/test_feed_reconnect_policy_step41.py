import pytest
from feed_reconnect_policy_step41 import FeedReconnectPolicy, ReconnectConfig


def policy(sample=0.5, **kwargs):
    return FeedReconnectPolicy(ReconnectConfig(**kwargs), random_fn=lambda: sample)


def test_exponential_backoff_grows_and_caps():
    p = policy(base_delay_ms=100, max_delay_ms=250, jitter_fraction=0)
    delays = [p.on_failure()["delay_ms"] for _ in range(4)]
    assert delays == [100, 200, 250, 250]


def test_jitter_is_bounded_and_deterministic():
    low = policy(0.0, base_delay_ms=100, max_delay_ms=500, jitter_fraction=0.2)
    high = policy(1.0, base_delay_ms=100, max_delay_ms=500, jitter_fraction=0.2)
    assert low.on_failure()["delay_ms"] == 80
    assert high.on_failure()["delay_ms"] == 120


def test_attempt_limit_stops_retries():
    p = policy(max_attempts=2, jitter_fraction=0)
    assert p.on_failure()["retry"] is True
    assert p.on_failure()["retry"] is True
    result = p.on_failure()
    assert result["retry"] is False
    assert result["reason"] == "MAX_ATTEMPTS_REACHED"


def test_non_retryable_failure_does_not_consume_attempt():
    p = policy()
    result = p.on_failure(retryable=False)
    assert result["retry"] is False
    assert p.snapshot()["consecutive_failures"] == 0


def test_short_connection_does_not_reset_failure_streak():
    p = policy()
    p.on_failure()
    assert p.on_stable_connection(connected_duration_ms=29_999) is False
    assert p.snapshot()["consecutive_failures"] == 1


def test_stable_connection_resets_failure_streak():
    p = policy()
    p.on_failure()
    assert p.on_stable_connection(connected_duration_ms=30_000) is True
    assert p.snapshot()["consecutive_failures"] == 0


def test_invalid_random_sample_rejected():
    p = FeedReconnectPolicy(random_fn=lambda: 1.5)
    with pytest.raises(ValueError):
        p.on_failure()


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        FeedReconnectPolicy(ReconnectConfig(base_delay_ms=500, max_delay_ms=100))
