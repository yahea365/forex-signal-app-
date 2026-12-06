from __future__ import annotations

import pytest
from app.request_throttle import SlidingWindowLimiter


class Clock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


def test_sliding_window_admits_until_limit_then_blocks_with_retry():
    clock = Clock()
    limiter = SlidingWindowLimiter(clock=clock)
    assert limiter.check(("198.51.100.1", "/api/scan/start"), limit=2, window_seconds=60) == (True, 0)
    assert limiter.check(("198.51.100.1", "/api/scan/start"), limit=2, window_seconds=60) == (True, 0)
    admitted, retry = limiter.check(("198.51.100.1", "/api/scan/start"), limit=2, window_seconds=60)
    assert admitted is False
    assert 1 <= retry <= 60


def test_sliding_window_expires_old_events():
    clock = Clock()
    limiter = SlidingWindowLimiter(clock=clock)
    key = ("client", "route")
    assert limiter.check(key, limit=1, window_seconds=10)[0]
    clock.advance(10.1)
    assert limiter.check(key, limit=1, window_seconds=10) == (True, 0)


def test_keys_and_routes_are_isolated():
    limiter = SlidingWindowLimiter(clock=Clock())
    assert limiter.check(("a", "/start"), limit=1, window_seconds=30)[0]
    assert limiter.check(("b", "/start"), limit=1, window_seconds=30)[0]
    assert limiter.check(("a", "/snapshot"), limit=1, window_seconds=30)[0]


def test_memory_cap_fails_closed_for_new_keys():
    limiter = SlidingWindowLimiter(max_keys=1, clock=Clock())
    assert limiter.check(("a", "route"), limit=5, window_seconds=60)[0]
    admitted, retry = limiter.check(("b", "route"), limit=5, window_seconds=60)
    assert admitted is False
    assert retry == 60


@pytest.mark.parametrize("limit,window", [(0, 60), (1, 0), (-1, 10)])
def test_invalid_policy_is_rejected(limit, window):
    with pytest.raises(ValueError):
        SlidingWindowLimiter(clock=Clock()).check(("a", "b"), limit=limit, window_seconds=window)
