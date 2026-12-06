"""Steps 291-300: bounded operational recovery primitives.

These primitives describe safe retry/readiness decisions; they do not supervise
or restart a production process. Deployment integration and staging validation
remain explicit external acceptance tasks.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class RecoveryConfig:
    base_delay_seconds: float = 2.0
    max_delay_seconds: float = 60.0
    multiplier: float = 2.0
    max_restarts: int = 5
    stable_period_seconds: float = 120.0

    def validate(self):
        for name in ("base_delay_seconds", "max_delay_seconds", "stable_period_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a positive finite number")
        if self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("max_delay_seconds must be >= base_delay_seconds")
        if isinstance(self.multiplier, bool) or not isinstance(self.multiplier, (int, float)) or not isfinite(self.multiplier) or self.multiplier < 1:
            raise ValueError("multiplier must be finite and >= 1")
        if isinstance(self.max_restarts, bool) or not isinstance(self.max_restarts, int) or self.max_restarts < 0:
            raise ValueError("max_restarts must be a non-negative integer")

class BoundedRecoveryPolicy:
    """Bounded restart/retry budget with exponential delay and stable reset."""
    def __init__(self, config: RecoveryConfig | None = None):
        self.config = config or RecoveryConfig()
        self.config.validate()
        self.failures = 0

    def failure(self, *, transient: bool = True):
        if not isinstance(transient, bool):
            raise ValueError("transient must be boolean")
        if not transient:
            return {"retry": False, "reason": "NON_TRANSIENT", "attempt": self.failures, "delay_seconds": None}
        if self.failures >= self.config.max_restarts:
            return {"retry": False, "reason": "RESTART_BUDGET_EXHAUSTED", "attempt": self.failures, "delay_seconds": None}
        self.failures += 1
        delay = min(self.config.max_delay_seconds,
                    self.config.base_delay_seconds * self.config.multiplier ** (self.failures - 1))
        return {"retry": True, "reason": "TRANSIENT_BACKOFF", "attempt": self.failures, "delay_seconds": delay}

    def stable(self, duration_seconds: float):
        if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)) or not isfinite(duration_seconds) or duration_seconds < 0:
            raise ValueError("duration_seconds must be finite and non-negative")
        if duration_seconds < self.config.stable_period_seconds:
            return False
        self.failures = 0
        return True

    def snapshot(self):
        return {"consecutive_failures": self.failures,
                "max_restarts": self.config.max_restarts}

def readiness_decision(*, database_ok: bool, storage_ok: bool,
                       provider_fresh: bool, shutting_down: bool = False):
    """Fail closed: operational readiness requires local dependencies and fresh feed."""
    flags = (database_ok, storage_ok, provider_fresh, shutting_down)
    if any(not isinstance(v, bool) for v in flags):
        raise ValueError("all readiness flags must be boolean")
    reasons = []
    if shutting_down: reasons.append("SHUTTING_DOWN")
    if not database_ok: reasons.append("DATABASE_UNAVAILABLE")
    if not storage_ok: reasons.append("STORAGE_UNAVAILABLE")
    if not provider_fresh: reasons.append("MARKET_DATA_NOT_FRESH")
    return {"ready": not reasons, "status": "READY" if not reasons else "NOT_READY",
            "reasons": reasons, "signals_allowed": not reasons}
