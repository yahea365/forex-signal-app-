"""Offline provider acceptance hardening, stages 1461-1760.

All components are deterministic/offline. No network client, secret store, live
provider credential, order path, or deployment action is included.
"""
from __future__ import annotations
from dataclasses import dataclass
from collections import OrderedDict
from threading import RLock
from typing import Any, Mapping
import hashlib, hmac, json, math, re, time

PROVIDERS = {"tiingo", "dxy", "news"}


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def sign_provenance(record: Mapping[str, Any], key: bytes) -> dict[str, Any]:
    if not isinstance(record, Mapping) or not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("invalid_signing_input")
    clean = dict(record)
    if "signature" in clean:
        raise ValueError("signature_field_forbidden")
    digest = hmac.new(key, _canonical(clean), hashlib.sha256).hexdigest()
    return {"record": clean, "signature": digest, "algorithm": "HMAC-SHA256"}


def verify_provenance(envelope: Mapping[str, Any], key: bytes) -> bool:
    try:
        if not isinstance(envelope, Mapping) or set(envelope) != {"record", "signature", "algorithm"}:
            return False
        if envelope["algorithm"] != "HMAC-SHA256" or not isinstance(envelope["signature"], str):
            return False
        expected = sign_provenance(envelope["record"], key)["signature"]
        return hmac.compare_digest(expected, envelope["signature"])
    except (ValueError, TypeError):
        return False


class ReplayGuard:
    """Thread-safe bounded nonce ledger; duplicate or expired nonces fail closed."""
    def __init__(self, capacity: int = 10000, ttl_ms: int = 300000):
        if isinstance(capacity, bool) or not isinstance(capacity, int) or not 1 <= capacity <= 1000000:
            raise ValueError("invalid_capacity")
        if isinstance(ttl_ms, bool) or not isinstance(ttl_ms, int) or not 1000 <= ttl_ms <= 86400000:
            raise ValueError("invalid_ttl")
        self.capacity, self.ttl_ms = capacity, ttl_ms
        self._seen: OrderedDict[str, int] = OrderedDict()
        self._lock = RLock()

    def accept(self, nonce: str, now_ms: int) -> bool:
        if not isinstance(nonce, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", nonce):
            return False
        if isinstance(now_ms, bool) or not isinstance(now_ms, int) or now_ms < 0:
            return False
        with self._lock:
            cutoff = now_ms - self.ttl_ms
            while self._seen and next(iter(self._seen.values())) < cutoff:
                self._seen.popitem(last=False)
            if nonce in self._seen:
                return False
            if len(self._seen) >= self.capacity:
                self._seen.popitem(last=False)
            self._seen[nonce] = now_ms
            return True


@dataclass(frozen=True)
class FreshnessPolicy:
    max_age_ms: int = 15000
    max_future_skew_ms: int = 2000
    def __post_init__(self):
        for name, value, low, high in (("max_age_ms", self.max_age_ms, 100, 86400000),
                                       ("max_future_skew_ms", self.max_future_skew_ms, 0, 60000)):
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValueError("invalid_" + name)


def assess_freshness(observed_at_ms: int, now_ms: int, policy: FreshnessPolicy | None = None) -> dict[str, Any]:
    policy = policy or FreshnessPolicy()
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in (observed_at_ms, now_ms)):
        return {"status": "WAIT", "reason": "invalid_timestamp", "age_ms": None}
    age = now_ms - observed_at_ms
    if age < -policy.max_future_skew_ms:
        return {"status": "WAIT", "reason": "timestamp_in_future", "age_ms": age}
    if age > policy.max_age_ms:
        return {"status": "WAIT", "reason": "stale_observation", "age_ms": age}
    return {"status": "PASS", "reason": None, "age_ms": age}


class ProviderCircuitBreaker:
    """Small thread-safe breaker; permits only one half-open probe."""
    def __init__(self, failure_threshold: int = 3, reset_timeout_ms: int = 30000):
        if isinstance(failure_threshold, bool) or not isinstance(failure_threshold, int) or not 1 <= failure_threshold <= 20:
            raise ValueError("invalid_failure_threshold")
        if isinstance(reset_timeout_ms, bool) or not isinstance(reset_timeout_ms, int) or not 100 <= reset_timeout_ms <= 3600000:
            raise ValueError("invalid_reset_timeout")
        self.threshold, self.reset_timeout_ms = failure_threshold, reset_timeout_ms
        self.failures, self.opened_at_ms, self.probe_in_flight = 0, None, False
        self._lock = RLock()

    def allow(self, now_ms: int) -> bool:
        if isinstance(now_ms, bool) or not isinstance(now_ms, int) or now_ms < 0:
            return False
        with self._lock:
            if self.opened_at_ms is None:
                return True
            if now_ms - self.opened_at_ms < self.reset_timeout_ms or self.probe_in_flight:
                return False
            self.probe_in_flight = True
            return True

    def success(self) -> None:
        with self._lock:
            self.failures, self.opened_at_ms, self.probe_in_flight = 0, None, False

    def failure(self, now_ms: int) -> None:
        if isinstance(now_ms, bool) or not isinstance(now_ms, int) or now_ms < 0:
            raise ValueError("invalid_now_ms")
        with self._lock:
            self.probe_in_flight = False
            self.failures += 1
            if self.failures >= self.threshold:
                self.opened_at_ms = now_ms

    def snapshot(self, now_ms: int) -> dict[str, Any]:
        with self._lock:
            if self.opened_at_ms is None:
                state = "CLOSED"
            elif now_ms - self.opened_at_ms >= self.reset_timeout_ms:
                state = "HALF_OPEN" if not self.probe_in_flight else "PROBE_IN_FLIGHT"
            else:
                state = "OPEN"
            return {"state": state, "failures": self.failures,
                    "probe_in_flight": self.probe_in_flight}


def normalize_provider_payload(provider: str, payload: Any, *, symbol: str) -> dict[str, Any]:
    """Normalize documented fixture shapes only; does not claim live API compatibility."""
    if provider not in PROVIDERS or not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9._-]{3,20}", symbol):
        return {"status": "WAIT", "reason": "invalid_provider_or_symbol"}
    try:
        if provider == "tiingo":
            if not isinstance(payload, list) or not payload or not isinstance(payload[0], Mapping): raise ValueError
            row = payload[0]
            bid, ask = row.get("bidPrice"), row.get("askPrice")
            ts = row.get("timestamp")
        elif provider == "dxy":
            if not isinstance(payload, Mapping): raise ValueError
            bid, ask, ts = payload.get("bid"), payload.get("ask"), payload.get("timestamp_ms")
        else:
            if not isinstance(payload, Mapping): raise ValueError
            # News is contextual metadata, not a quote source.
            items = payload.get("items")
            if not isinstance(items, list): raise ValueError
            return {"status": "PASS", "provider": provider, "symbol": symbol,
                    "event_count": len(items), "quote_eligible": False}
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in (bid, ask)):
            raise ValueError
        if ask < bid or isinstance(ts, bool) or not isinstance(ts, (str, int)):
            raise ValueError
        return {"status": "PASS", "provider": provider, "symbol": symbol,
                "bid": float(bid), "ask": float(ask), "timestamp": ts,
                "quote_eligible": True}
    except (ValueError, TypeError, KeyError):
        return {"status": "WAIT", "reason": "provider_payload_invalid", "provider": provider}


def staging_acceptance(evidence: Mapping[str, Any] | None) -> dict[str, Any]:
    """Fail-closed evidence checklist; references are IDs, never secret values."""
    required = ("provider_host_review_id", "tls_test_id", "secret_manager_review_id",
                "auth_test_id", "independent_feed_test_id", "operator_approval_id")
    if not isinstance(evidence, Mapping):
        return {"status": "WAIT", "missing": list(required), "deployment_allowed": False}
    missing = [k for k in required if not isinstance(evidence.get(k), str) or
               not re.fullmatch(r"[A-Za-z0-9._:-]{4,120}", evidence[k])]
    return {"status": "PASS" if not missing else "WAIT", "missing": missing,
            "deployment_allowed": False, "execution_enabled": False, "orders_sent": 0}


class SafeProviderMetrics:
    """Allowlisted counters only; no URLs, payloads, headers, or secrets."""
    ALLOWED = {"request_ok", "request_error", "timeout", "rate_limited", "stale_data", "schema_error"}
    def __init__(self): self._counts = {k: 0 for k in self.ALLOWED}; self._lock = RLock()
    def increment(self, name: str, amount: int = 1) -> None:
        if name not in self.ALLOWED or isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= amount <= 1000000:
            raise ValueError("invalid_metric")
        with self._lock: self._counts[name] += amount
    def snapshot(self) -> dict[str, int]:
        with self._lock: return dict(self._counts)


def provider_readiness(*, authenticated: bool, tls_verified: bool, independent: bool,
                       fresh: bool, schema_valid: bool, operator_approved: bool) -> dict[str, Any]:
    checks = {"authenticated": authenticated, "tls_verified": tls_verified,
              "independent": independent, "fresh": fresh,
              "schema_valid": schema_valid, "operator_approved": operator_approved}
    valid = all(type(v) is bool and v for v in checks.values())
    return {"status": "PASS" if valid else "WAIT", "checks": checks,
            "execution_enabled": False, "deployment_allowed": False, "orders_sent": 0}
