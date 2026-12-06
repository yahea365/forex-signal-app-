"""Bounded in-process sliding-window throttling for expensive API actions.

The cloud deployment is deliberately single-replica. This limiter is therefore
process-local; multi-replica deployment requires a shared atomic rate-limit store.
"""
from __future__ import annotations
from collections import deque
from threading import RLock
from time import monotonic


class SlidingWindowLimiter:
    def __init__(self, *, max_keys: int = 4096, clock=monotonic):
        if max_keys < 1:
            raise ValueError("max_keys must be positive")
        self.max_keys = max_keys
        self.clock = clock
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._lock = RLock()

    def check(self, key: tuple[str, str], *, limit: int, window_seconds: float) -> tuple[bool, int]:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window_seconds must be positive")
        now = self.clock()
        cutoff = now - window_seconds
        with self._lock:
            # Bound memory and discard expired buckets before admitting a new key.
            for old_key in list(self._events):
                bucket = self._events[old_key]
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if not bucket:
                    del self._events[old_key]
            bucket = self._events.get(key)
            if bucket is None:
                if len(self._events) >= self.max_keys:
                    return False, max(1, int(window_seconds))
                bucket = deque()
                self._events[key] = bucket
            if len(bucket) >= limit:
                retry = max(1, int(bucket[0] + window_seconds - now + 0.999))
                return False, retry
            bucket.append(now)
            return True, 0


__all__ = ["SlidingWindowLimiter"]
