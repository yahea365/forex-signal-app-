"""Step 41: bounded exponential reconnect policy for live-feed transports.

This module decides *when* a transport may retry. It does not open sockets,
store credentials, or mark a feed healthy. A successful TCP/WebSocket connect
must still pass the independent heartbeat and quote-health checks.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Callable


@dataclass(frozen=True)
class ReconnectConfig:
    base_delay_ms: int = 1_000
    max_delay_ms: int = 30_000
    multiplier: float = 2.0
    jitter_fraction: float = 0.10
    max_attempts: int = 8
    stable_reset_ms: int = 30_000

    def validate(self) -> None:
        for name in ("base_delay_ms", "max_delay_ms", "max_attempts", "stable_reset_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.max_delay_ms < self.base_delay_ms:
            raise ValueError("max_delay_ms cannot be lower than base_delay_ms")
        if isinstance(self.multiplier, bool) or not isinstance(self.multiplier, (int, float)) or not isfinite(self.multiplier) or self.multiplier < 1:
            raise ValueError("multiplier must be finite and >= 1")
        if isinstance(self.jitter_fraction, bool) or not isinstance(self.jitter_fraction, (int, float)) or not isfinite(self.jitter_fraction) or not 0 <= self.jitter_fraction <= 0.5:
            raise ValueError("jitter_fraction must be between 0 and 0.5")


class FeedReconnectPolicy:
    """Deterministic-testable backoff policy; random_fn must return [0, 1]."""

    def __init__(self, config: ReconnectConfig | None = None,
                 random_fn: Callable[[], float] | None = None) -> None:
        self.config = config or ReconnectConfig()
        self.config.validate()
        self.random_fn = random_fn or __import__("random").random
        self.failure_count = 0

    def on_failure(self, *, retryable: bool = True) -> dict[str, int | bool | str | None]:
        if not isinstance(retryable, bool):
            raise ValueError("retryable must be boolean")
        if not retryable:
            return {"retry": False, "reason": "NON_RETRYABLE_FAILURE", "attempt": self.failure_count, "delay_ms": None}
        if self.failure_count >= self.config.max_attempts:
            return {"retry": False, "reason": "MAX_ATTEMPTS_REACHED", "attempt": self.failure_count, "delay_ms": None}

        self.failure_count += 1
        raw = min(self.config.max_delay_ms,
                  self.config.base_delay_ms * (self.config.multiplier ** (self.failure_count - 1)))
        sample = self.random_fn()
        if isinstance(sample, bool) or not isinstance(sample, (int, float)) or not isfinite(sample) or not 0 <= sample <= 1:
            raise ValueError("random_fn must return a finite value between 0 and 1")
        factor = 1 + ((sample * 2 - 1) * self.config.jitter_fraction)
        delay = max(1, min(self.config.max_delay_ms, int(round(raw * factor))))
        return {"retry": True, "reason": "TRANSIENT_FAILURE_BACKOFF", "attempt": self.failure_count, "delay_ms": delay}

    def on_stable_connection(self, *, connected_duration_ms: int) -> bool:
        if isinstance(connected_duration_ms, bool) or not isinstance(connected_duration_ms, int) or connected_duration_ms < 0:
            raise ValueError("connected_duration_ms must be a non-negative integer")
        if connected_duration_ms < self.config.stable_reset_ms:
            return False
        self.failure_count = 0
        return True

    def snapshot(self) -> dict[str, int]:
        return {"consecutive_failures": self.failure_count,
                "max_attempts": self.config.max_attempts,
                "stable_reset_ms": self.config.stable_reset_ms}
