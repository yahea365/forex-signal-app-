"""Offline provider control-plane hardening, stages 1111-1260.

This module deliberately performs no network I/O and never treats configured
credentials as authenticated. It supplies bounded lifecycle, circuit-breaker,
rate-limit, provenance and readiness primitives for later real-provider work.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from threading import RLock
from typing import Any, Mapping
import hashlib
import math
import re
import time

PROVIDERS = ("tiingo", "dxy", "news")
STATES = {"STOPPED", "CONFIGURED", "CONNECTING", "READY", "DEGRADED", "OPEN_CIRCUIT"}
SENSITIVE_KEY_RE = re.compile(r"(TOKEN|SECRET|PASSWORD|API.?KEY|AUTH|CREDENTIAL)", re.I)


def _now_ms(value: int | None = None) -> int:
    if value is None:
        return int(time.time() * 1000)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("now_ms_must_be_nonnegative_integer")
    return value


def secret_inventory(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Report names/presence only; never return values, lengths or hashes."""
    source = env if env is not None else {}
    required = {"tiingo": ("TIINGO_API_TOKEN",), "dxy": ("REALMARKETAPI_KEY",),
                "news": ("FINANCE_CALENDAR_API_KEY",)}
    providers: dict[str, Any] = {}
    for provider, names in required.items():
        present = [name for name in names if isinstance(source.get(name), str) and bool(source[name].strip())]
        providers[provider] = {"configured": len(present) == len(names), "key_names": list(names),
                               "present_key_names": present, "values_exposed": False}
    return {"providers": providers, "configured_count": sum(x["configured"] for x in providers.values()),
            "values_exposed": False, "status": "CONFIGURED" if all(x["configured"] for x in providers.values()) else "WAIT"}


def redact_mapping(value: Any, *, depth: int = 0) -> Any:
    """Bounded recursive redaction for diagnostic payloads."""
    if depth > 8:
        return "[depth-limited]"
    if isinstance(value, Mapping):
        out = {}
        for key, item in list(value.items())[:100]:
            name = str(key)
            out[name] = "[REDACTED]" if SENSITIVE_KEY_RE.search(name) else redact_mapping(item, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [redact_mapping(x, depth=depth + 1) for x in list(value)[:100]]
    if isinstance(value, str):
        # Avoid accidental bearer/API token leakage in free-form diagnostics.
        text = value[:500]
        text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*", r"\1[REDACTED]", text)
        text = re.sub(r"(?i)(api[_ -]?key|token|secret|password)(\s*[:=]\s*)[^\s,;]+", r"\1\2[REDACTED]", text)
        return text
    if value is None or isinstance(value, (bool, int, float)):
        return value if not isinstance(value, float) or math.isfinite(value) else None
    return f"<{type(value).__name__}>"


@dataclass
class ProviderRuntime:
    name: str
    state: str = "STOPPED"
    configured: bool = False
    authenticated: bool = False
    last_success_ms: int | None = None
    last_error_code: str | None = None
    consecutive_failures: int = 0
    circuit_open_until_ms: int | None = None
    request_times_ms: deque = field(default_factory=deque)
    generation: int = 0


class ProviderControlPlane:
    """Thread-safe, in-memory provider lifecycle governance (not a connector)."""
    def __init__(self, *, failure_threshold: int = 3, cooldown_ms: int = 30_000,
                 max_requests_per_minute: int = 30, env: Mapping[str, str] | None = None):
        if isinstance(failure_threshold, bool) or not isinstance(failure_threshold, int) or not 1 <= failure_threshold <= 20:
            raise ValueError("invalid_failure_threshold")
        if isinstance(cooldown_ms, bool) or not isinstance(cooldown_ms, int) or not 1000 <= cooldown_ms <= 3_600_000:
            raise ValueError("invalid_cooldown_ms")
        if isinstance(max_requests_per_minute, bool) or not isinstance(max_requests_per_minute, int) or not 1 <= max_requests_per_minute <= 600:
            raise ValueError("invalid_rate_limit")
        self._lock = RLock()
        self.failure_threshold, self.cooldown_ms = failure_threshold, cooldown_ms
        self.max_requests_per_minute = max_requests_per_minute
        self.secrets = secret_inventory(env)
        self._items = {name: ProviderRuntime(name=name,
                       state="CONFIGURED" if self.secrets["providers"][name]["configured"] else "STOPPED",
                       configured=self.secrets["providers"][name]["configured"]) for name in PROVIDERS}
        self._events: deque = deque(maxlen=200)

    def _event(self, provider: str, event: str, now: int, code: str | None = None) -> None:
        self._events.append({"provider": provider, "event": event, "at_ms": now,
                             "code": code, "credentials_exposed": False})

    def transition(self, provider: str, state: str, *, now_ms: int | None = None,
                   authenticated: bool = False) -> dict[str, Any]:
        now = _now_ms(now_ms)
        if provider not in self._items or state not in STATES:
            return {"accepted": False, "reason": "unknown_provider_or_state"}
        if authenticated is not False:
            # Authentication can only be established by a future verified adapter.
            return {"accepted": False, "reason": "authentication_evidence_required"}
        with self._lock:
            item = self._items[provider]
            if state == "READY":
                return {"accepted": False, "reason": "verified_health_evidence_required"}
            if state == "CONFIGURED" and not item.configured:
                return {"accepted": False, "reason": "credentials_not_configured"}
            if state == "OPEN_CIRCUIT" and item.circuit_open_until_ms is None:
                return {"accepted": False, "reason": "circuit_deadline_missing"}
            item.state, item.authenticated = state, False
            item.generation += 1
            self._event(provider, "state:" + state, now)
            return {"accepted": True, "provider": provider, "state": state,
                    "generation": item.generation, "authenticated": False}

    def record_success(self, provider: str, *, now_ms: int | None = None,
                       evidence_id: str | None = None) -> dict[str, Any]:
        now = _now_ms(now_ms)
        if provider not in self._items:
            return {"accepted": False, "reason": "unknown_provider"}
        # A success event is telemetry only; no auth/READY promotion is possible here.
        with self._lock:
            item = self._items[provider]
            if item.state == "OPEN_CIRCUIT":
                return {"accepted": False, "reason": "circuit_half_open_probe_required"}
            item.last_success_ms, item.consecutive_failures = now, 0
            item.last_error_code = None
            item.state = "DEGRADED"
            digest = hashlib.sha256(evidence_id.encode()).hexdigest()[:16] if isinstance(evidence_id, str) and evidence_id else None
            self._event(provider, "success_observed", now)
            return {"accepted": True, "state": item.state, "evidence_fingerprint": digest,
                    "authenticated": False}

    def record_failure(self, provider: str, *, error_code: str = "provider_error",
                       now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms(now_ms)
        if provider not in self._items:
            return {"accepted": False, "reason": "unknown_provider"}
        safe_code = re.sub(r"[^a-zA-Z0-9_.-]", "_", str(error_code))[:64] or "provider_error"
        with self._lock:
            item = self._items[provider]
            item.consecutive_failures += 1
            item.last_error_code = safe_code
            if item.consecutive_failures >= self.failure_threshold:
                item.state, item.circuit_open_until_ms = "OPEN_CIRCUIT", now + self.cooldown_ms
            else:
                item.state = "DEGRADED"
            self._event(provider, "failure", now, safe_code)
            return {"accepted": True, "state": item.state,
                    "consecutive_failures": item.consecutive_failures,
                    "retry_after_ms": max(0, (item.circuit_open_until_ms or now) - now)}

    def allow_request(self, provider: str, *, now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms(now_ms)
        if provider not in self._items:
            return {"allowed": False, "reason": "unknown_provider"}
        with self._lock:
            item = self._items[provider]
            while item.request_times_ms and item.request_times_ms[0] <= now - 60_000:
                item.request_times_ms.popleft()
            if item.state == "OPEN_CIRCUIT":
                if item.circuit_open_until_ms is None or now < item.circuit_open_until_ms:
                    return {"allowed": False, "reason": "circuit_open"}
                return {"allowed": False, "reason": "half_open_probe_not_implemented"}
            if len(item.request_times_ms) >= self.max_requests_per_minute:
                return {"allowed": False, "reason": "rate_limited", "retry_after_ms": max(0, item.request_times_ms[0] + 60_000 - now)}
            item.request_times_ms.append(now)
            return {"allowed": True, "remaining": self.max_requests_per_minute - len(item.request_times_ms)}

    def status(self, *, now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms(now_ms)
        with self._lock:
            providers = {}
            for name, item in self._items.items():
                providers[name] = {"state": item.state, "configured": item.configured,
                    "authenticated": False, "last_success_ms": item.last_success_ms,
                    "last_error_code": item.last_error_code,
                    "consecutive_failures": item.consecutive_failures,
                    "circuit_open": item.state == "OPEN_CIRCUIT" and (item.circuit_open_until_ms or 0) > now,
                    "generation": item.generation, "rate_window_count": len(item.request_times_ms)}
            return {"status": "WAIT", "providers": providers,
                    "events": list(self._events)[-30:], "event_count": len(self._events),
                    "secret_inventory": self.secrets, "network_calls_performed": 0,
                    "execution_enabled": False, "deployment_allowed": False, "orders_sent": 0}


def validate_provider_observation(observation: Any, *, now_ms: int | None = None,
                                  max_age_ms: int = 30_000) -> dict[str, Any]:
    now = _now_ms(now_ms)
    if not isinstance(observation, Mapping):
        return {"valid": False, "errors": ["observation_not_object"]}
    errors = []
    symbol = observation.get("symbol")
    source = observation.get("source")
    ts = observation.get("timestamp_utc_ms")
    bid, ask = observation.get("bid"), observation.get("ask")
    if symbol not in {"EURUSD", "GBPUSD"}: errors.append("unsupported_symbol")
    if not isinstance(source, str) or not source.strip() or len(source) > 80: errors.append("invalid_source")
    if isinstance(ts, bool) or not isinstance(ts, int): errors.append("timestamp_not_integer")
    elif ts > now: errors.append("timestamp_in_future")
    elif now - ts > max_age_ms: errors.append("stale_observation")
    for name, price in (("bid", bid), ("ask", ask)):
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            errors.append(name + "_invalid")
    if not any(x.endswith("_invalid") for x in errors) and isinstance(bid, (int, float)) and isinstance(ask, (int, float)) and ask < bid:
        errors.append("crossed_market")
    return {"valid": not errors, "errors": errors, "age_ms": now-ts if isinstance(ts, int) and not isinstance(ts, bool) else None,
            "identity_authenticated": False, "independent_source_verified": False}


def build_provider_readiness(status: Mapping[str, Any]) -> dict[str, Any]:
    providers = status.get("providers") if isinstance(status, Mapping) else None
    names = list(PROVIDERS)
    all_ready = isinstance(providers, Mapping) and all(
        isinstance(providers.get(name), Mapping) and providers[name].get("state") == "READY"
        and providers[name].get("authenticated") is True for name in names)
    return {"status": "PASS" if all_ready else "WAIT", "all_providers_verified": all_ready,
            "reason": "verified_provider_evidence_missing" if not all_ready else None,
            "execution_enabled": False, "deployment_allowed": False, "orders_sent": 0}
