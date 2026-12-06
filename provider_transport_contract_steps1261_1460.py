"""Offline connector/transport contract for stages 1261-1460.

No network client is bundled or invoked. Callers must inject a transport; only
GET is permitted, destinations are explicit HTTPS origins, and all retries are
bounded. This module is a contract/harness, not evidence of live connectivity.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit
import hashlib, json, math, re, time

ALLOWED_PROVIDERS = {"tiingo", "dxy", "news"}
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}

@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_ms: int = 250
    max_delay_ms: int = 2000
    def __post_init__(self):
        if isinstance(self.max_attempts, bool) or not isinstance(self.max_attempts, int) or not 1 <= self.max_attempts <= 5:
            raise ValueError("max_attempts_out_of_range")
        if isinstance(self.base_delay_ms, bool) or not isinstance(self.base_delay_ms, int) or not 0 <= self.base_delay_ms <= 5000:
            raise ValueError("base_delay_out_of_range")
        if isinstance(self.max_delay_ms, bool) or not isinstance(self.max_delay_ms, int) or self.max_delay_ms < self.base_delay_ms or self.max_delay_ms > 10000:
            raise ValueError("max_delay_out_of_range")
    def delay_ms(self, retry_index: int) -> int:
        if isinstance(retry_index, bool) or not isinstance(retry_index, int) or retry_index < 0:
            raise ValueError("invalid_retry_index")
        return min(self.max_delay_ms, self.base_delay_ms * (2 ** min(retry_index, 16)))

@dataclass(frozen=True)
class TransportResponse:
    status_code: int
    body: Any
    headers: Mapping[str, str] | None = None


def validate_destination(url: str, *, allowed_hosts: set[str]) -> dict[str, Any]:
    if not isinstance(url, str) or len(url) > 2048:
        return {"valid": False, "reason": "invalid_url"}
    try: p = urlsplit(url)
    except ValueError: return {"valid": False, "reason": "invalid_url"}
    host = (p.hostname or "").lower().rstrip(".")
    if p.scheme != "https" or not host or p.username or p.password or p.port not in (None, 443):
        return {"valid": False, "reason": "https_origin_required"}
    if p.fragment:
        return {"valid": False, "reason": "fragment_not_allowed"}
    if host not in {h.lower().rstrip(".") for h in allowed_hosts}:
        return {"valid": False, "reason": "host_not_allowlisted"}
    if re.search(r"(?i)(api[_-]?key|token|secret|password)=", p.query):
        return {"valid": False, "reason": "credential_in_url_forbidden"}
    return {"valid": True, "host": host, "path": p.path or "/"}


def _body_size(body: Any) -> int:
    try: return len(json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())
    except (TypeError, ValueError): return 2**63 - 1

class ProviderTransportContract:
    """Runs an injected synchronous GET transport with bounded retries."""
    def __init__(self, transport: Callable[..., TransportResponse] | None = None,
                 *, allowed_hosts: Mapping[str, set[str]] | None = None,
                 retry_policy: RetryPolicy | None = None, timeout_s: float = 5.0,
                 max_response_bytes: int = 1_000_000, sleeper: Callable[[float], None] | None = None):
        if not math.isfinite(timeout_s) or not 0.1 <= timeout_s <= 30:
            raise ValueError("timeout_out_of_range")
        if isinstance(max_response_bytes, bool) or not isinstance(max_response_bytes, int) or not 1 <= max_response_bytes <= 5_000_000:
            raise ValueError("response_limit_out_of_range")
        self.transport = transport
        self.allowed_hosts = dict(allowed_hosts or {})
        self.retry_policy = retry_policy or RetryPolicy()
        self.timeout_s, self.max_response_bytes = timeout_s, max_response_bytes
        self.sleeper = sleeper or (lambda _: None)
        self.calls = 0

    def get(self, provider: str, url: str, *, now_ms: int | None = None) -> dict[str, Any]:
        if provider not in ALLOWED_PROVIDERS:
            return self._result(False, "unknown_provider")
        dest = validate_destination(url, allowed_hosts=self.allowed_hosts.get(provider, set()))
        if not dest["valid"]: return self._result(False, dest["reason"])
        if self.transport is None: return self._result(False, "transport_not_injected")
        attempts = 0
        while attempts < self.retry_policy.max_attempts:
            attempts += 1; self.calls += 1
            try:
                response = self.transport("GET", url, timeout=self.timeout_s, headers={"Accept":"application/json"})
                if not isinstance(response, TransportResponse):
                    return self._result(False, "invalid_transport_response", attempts)
                if response.status_code in RETRYABLE_STATUS and attempts < self.retry_policy.max_attempts:
                    self.sleeper(self.retry_policy.delay_ms(attempts-1) / 1000); continue
                if response.status_code < 200 or response.status_code >= 300:
                    return self._result(False, "http_status_rejected", attempts, status=response.status_code)
                if _body_size(response.body) > self.max_response_bytes:
                    return self._result(False, "response_too_large", attempts, status=response.status_code)
                if not isinstance(response.body, (dict, list)):
                    return self._result(False, "response_json_shape_invalid", attempts, status=response.status_code)
                digest = hashlib.sha256(json.dumps(response.body, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
                return {"ok":True,"reason":None,"attempts":attempts,"status_code":response.status_code,
                        "provider":provider,"host":dest["host"],"body":response.body,"body_sha256":digest,
                        "credentials_exposed":False,"orders_sent":0,"execution_enabled":False}
            except TimeoutError:
                if attempts < self.retry_policy.max_attempts:
                    self.sleeper(self.retry_policy.delay_ms(attempts-1)/1000); continue
                return self._result(False,"transport_timeout",attempts)
            except Exception as exc:
                # Exception text may contain secrets; never expose it.
                return self._result(False,"transport_exception",attempts)
        return self._result(False,"retry_exhausted",attempts)

    @staticmethod
    def _result(ok: bool, reason: str, attempts: int = 0, **extra: Any) -> dict[str, Any]:
        return {"ok":ok,"reason":reason,"attempts":attempts,**extra,"credentials_exposed":False,
                "orders_sent":0,"execution_enabled":False}


def assess_clock_skew(provider_time_ms: int, local_time_ms: int, *, tolerance_ms: int = 5000) -> dict[str, Any]:
    for value, name in ((provider_time_ms,"provider_time_ms"),(local_time_ms,"local_time_ms"),(tolerance_ms,"tolerance_ms")):
        if isinstance(value,bool) or not isinstance(value,int) or value < 0: raise ValueError("invalid_"+name)
    if tolerance_ms > 60000: raise ValueError("tolerance_too_large")
    skew = provider_time_ms-local_time_ms
    return {"skew_ms":skew,"within_tolerance":abs(skew)<=tolerance_ms,
            "status":"PASS" if abs(skew)<=tolerance_ms else "WAIT"}


def build_provenance(provider: str, source_id: str, observed_at_ms: int, payload: Any) -> dict[str, Any]:
    if provider not in ALLOWED_PROVIDERS: raise ValueError("unknown_provider")
    if not isinstance(source_id,str) or not source_id.strip() or len(source_id)>120: raise ValueError("invalid_source_id")
    if isinstance(observed_at_ms,bool) or not isinstance(observed_at_ms,int) or observed_at_ms<0: raise ValueError("invalid_observed_at")
    size = _body_size(payload)
    if size > 1_000_000: raise ValueError("payload_invalid_or_too_large")
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",",":"))
    return {"provider":provider,"source_id":source_id,"observed_at_ms":observed_at_ms,
            "payload_sha256":hashlib.sha256(canonical.encode()).hexdigest(),"payload_bytes":size,
            "provider_authenticated":False,"source_independence_verified":False}


def reconcile_quotes(quotes: list[Mapping[str, Any]], *, max_midpoint_deviation_bps: float = 5.0) -> dict[str, Any]:
    if not isinstance(quotes,list) or not 2 <= len(quotes) <= 5:
        return {"status":"WAIT","reason":"two_to_five_sources_required","accepted":False}
    if not math.isfinite(max_midpoint_deviation_bps) or not 0 < max_midpoint_deviation_bps <= 100:
        raise ValueError("invalid_deviation_limit")
    mids=[]; sources=set()
    for q in quotes:
        if not isinstance(q,Mapping): return {"status":"WAIT","reason":"invalid_quote","accepted":False}
        source=q.get("source"); bid=q.get("bid"); ask=q.get("ask")
        if not isinstance(source,str) or not source.strip() or source in sources:
            return {"status":"WAIT","reason":"duplicate_or_invalid_source","accepted":False}
        if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or x<=0 for x in (bid,ask)) or ask<bid:
            return {"status":"WAIT","reason":"invalid_bid_ask","accepted":False}
        sources.add(source); mids.append((bid+ask)/2)
    center=sorted(mids)[len(mids)//2] if len(mids)%2 else sum(sorted(mids)[len(mids)//2-1:len(mids)//2+1])/2
    deviations=[abs(m-center)/center*10000 for m in mids]
    if max(deviations)>max_midpoint_deviation_bps:
        return {"status":"WAIT","reason":"source_deviation_exceeded","accepted":False,"max_deviation_bps":max(deviations)}
    return {"status":"PASS","reason":None,"accepted":True,"source_count":len(sources),
            "median_midpoint":center,"max_deviation_bps":max(deviations),"independence_verified":False}
