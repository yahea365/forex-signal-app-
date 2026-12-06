"""Stages 451-600: offline integration, cache, secret, health and mobile release gates.

This module deliberately performs no network access, stores no credentials, emits no
trading signals and cannot route orders. It provides deterministic validation helpers.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping
import hashlib, json, math, os, re, time

ALLOWED_SYMBOLS = {"EURUSD", "GBPUSD"}
ALLOWED_TF = {"M5", "M15", "H1", "H4", "D1"}
MAX_CACHE_ENTRIES = 1000
MAX_CACHE_AGE_MS = 120_000
SECRET_ENV_KEYS = ("TIINGO_API_TOKEN", "REALMARKETAPI_KEY", "FC_API_KEY")

def _utc_ms(value: Any) -> int:
    if isinstance(value, bool): raise ValueError("invalid_timestamp")
    if isinstance(value, (int,float)) and math.isfinite(value): return int(value)
    if not isinstance(value,str): raise ValueError("invalid_timestamp")
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None: raise ValueError("timezone_required")
    return int(dt.timestamp()*1000)

def provider_lifecycle(state: str, action: str) -> dict:
    transitions={"STOPPED":{"start":"CONNECTING"},
      "CONNECTING":{"connected":"READY","failure":"DEGRADED","stop":"STOPPED"},
      "READY":{"failure":"DEGRADED","stop":"STOPPED","stale":"DEGRADED"},
      "DEGRADED":{"retry":"CONNECTING","stop":"STOPPED"}}
    nxt=transitions.get(state,{}).get(action)
    return {"accepted":nxt is not None,"state":nxt or state,
      "signals_allowed":False,"orders_sent":0}

def validate_quote_cache(entry: Any, *, now_ms: int, max_age_ms: int=MAX_CACHE_AGE_MS) -> dict:
    errors=[]
    if not isinstance(entry,Mapping): return {"status":"REJECT","errors":["entry_not_object"],"usable":False}
    if entry.get("symbol") not in ALLOWED_SYMBOLS: errors.append("unsupported_symbol")
    if entry.get("timeframe") not in ALLOWED_TF: errors.append("unsupported_timeframe")
    try:
        ts=_utc_ms(entry.get("timestamp"))
        if ts>now_ms+5000: errors.append("future_timestamp")
        if now_ms-ts>max_age_ms: errors.append("stale_entry")
    except (ValueError,TypeError,OverflowError): errors.append("invalid_timestamp")
    bid,ask=entry.get("bid"),entry.get("ask")
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in (bid,ask)):
        errors.append("invalid_bid_ask")
    elif ask<bid: errors.append("crossed_market")
    return {"status":"PASS" if not errors else "REJECT","errors":errors,"usable":not errors,
            "signal_eligible":False,"execution_enabled":False}

def cache_fingerprint(entry: Mapping[str,Any]) -> str:
    safe={k:entry[k] for k in sorted(entry) if k in {"symbol","timeframe","timestamp","bid","ask","provider_request_id"}}
    return hashlib.sha256(json.dumps(safe,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

class QuoteCache:
    """Bounded in-memory cache with monotonic anti-replay protection."""
    def __init__(self, max_entries: int=MAX_CACHE_ENTRIES):
        if isinstance(max_entries,bool) or not isinstance(max_entries,int) or not 1<=max_entries<=MAX_CACHE_ENTRIES:
            raise ValueError("invalid_cache_capacity")
        self.max_entries=max_entries; self._items={}; self._last_ts={}
    def put(self, entry: Mapping[str,Any], *, now_ms: int) -> dict:
        checked=validate_quote_cache(entry,now_ms=now_ms)
        if not checked["usable"]: return {"accepted":False,"reason":checked["errors"]}
        key=(entry["symbol"],entry["timeframe"])
        ts=_utc_ms(entry["timestamp"])
        if ts<=self._last_ts.get(key,-1): return {"accepted":False,"reason":["replay_or_out_of_order"]}
        self._last_ts[key]=ts
        self._items[key]=dict(entry)
        while len(self._items)>self.max_entries: self._items.pop(next(iter(self._items)))
        return {"accepted":True,"fingerprint":cache_fingerprint(entry)}
    def get(self,symbol:str,timeframe:str,*,now_ms:int)->dict:
        item=self._items.get((symbol,timeframe))
        if item is None: return {"status":"MISS","usable":False}
        checked=validate_quote_cache(item,now_ms=now_ms)
        return {"status":"HIT" if checked["usable"] else "STALE","usable":checked["usable"],
                "entry":dict(item) if checked["usable"] else None,"errors":checked["errors"]}

def secret_readiness(env: Mapping[str,str]|None=None) -> dict:
    env=os.environ if env is None else env
    present=[k for k in SECRET_ENV_KEYS if isinstance(env.get(k),str) and bool(env.get(k).strip())]
    return {"status":"READY" if present else "MISSING","configured_keys":present,
      "values_exposed":False,"secrets_persisted":False,"client_delivery_allowed":False}

def validate_secret_policy(name:str,value:Any)->dict:
    ok=name in SECRET_ENV_KEYS and isinstance(value,str) and 8<=len(value)<=4096 and not any(c.isspace() for c in value)
    return {"valid":ok,"reason":None if ok else "invalid_secret_input",
      "log_value":False,"persist_to_project":False,"send_to_client":False}

def provider_readiness(provider_status:Mapping[str,Any], secret_status:Mapping[str,Any])->dict:
    ok=provider_status.get("state")=="READY" and provider_status.get("authenticated") is True and secret_status.get("status")=="READY"
    return {"status":"READY" if ok else "WAIT","reason":None if ok else "provider_or_secret_not_verified",
      "signal_eligible":False,"execution_enabled":False}

def health_report(*,api_ok:bool,provider_ok:bool,cache_ok:bool,last_data_timestamp:Any,now_ms:int)->dict:
    try: fresh=0<=now_ms-_utc_ms(last_data_timestamp)<=MAX_CACHE_AGE_MS
    except (ValueError,TypeError,OverflowError): fresh=False
    ready=bool(api_ok and provider_ok and cache_ok and fresh)
    return {"health":"OK" if api_ok else "ERROR","readiness":"READY" if ready else "WAIT",
      "checks":{"api":bool(api_ok),"provider":bool(provider_ok),"cache":bool(cache_ok),"fresh_data":fresh},
      "signal_eligible":False,"execution_enabled":False}

def mobile_release_gate(*,api_contract_tests:bool,secure_transport:bool,auth_enabled:bool,
                        push_tested:bool,android_device_tested:bool,provider_verified:bool)->dict:
    checks={"api_contract_tests":api_contract_tests,"secure_transport":secure_transport,
      "auth_enabled":auth_enabled,"push_tested":push_tested,
      "android_device_tested":android_device_tested,"provider_verified":provider_verified}
    passed=all(v is True for v in checks.values())
    return {"status":"PASS" if passed else "BLOCKED","checks":checks,
      "apk_release_allowed":False,"deployment_allowed":False,
      "reason":None if passed else "release_evidence_incomplete"}

def scan_request_policy(*,enabled:bool,interval_seconds:Any)->dict:
    valid=not isinstance(interval_seconds,bool) and isinstance(interval_seconds,(int,float)) and math.isfinite(interval_seconds) and 15<=interval_seconds<=3600
    return {"accepted":bool(enabled and valid),"interval_seconds":float(interval_seconds) if valid else None,
      "reason":None if enabled and valid else "disabled_or_invalid_interval",
      "orders_sent":0,"execution_enabled":False}

def sanitize_diagnostic(value:Any)->Any:
    """Redact token-like values and nested credential fields from diagnostics."""
    secret_keys={"token","api_key","apikey","authorization","password","secret","bearer"}
    if isinstance(value,Mapping):
        return {str(k):("[REDACTED]" if str(k).lower() in secret_keys else sanitize_diagnostic(v)) for k,v in value.items()}
    if isinstance(value,list): return [sanitize_diagnostic(v) for v in value]
    if isinstance(value,tuple): return [sanitize_diagnostic(v) for v in value]
    if isinstance(value,str):
        value=re.sub(r"(?i)(bearer\\s+)[A-Za-z0-9._~+/-]+=*",r"\\1[REDACTED]",value)
        return re.sub(r"(?i)(api[_-]?key|token|password|secret)(\\s*[:=]\\s*)[^\\s,;]+",r"\\1\\2[REDACTED]",value)
    return value

def audit_snapshot(snapshot:Any,*,expected_symbol:str,now_ms:int)->dict:
    errors=[]
    if not isinstance(snapshot,Mapping): return {"status":"REJECT","errors":["snapshot_not_object"]}
    if expected_symbol not in ALLOWED_SYMBOLS or snapshot.get("symbol")!=expected_symbol: errors.append("symbol_mismatch")
    if snapshot.get("execution_enabled") is not False: errors.append("execution_must_be_disabled")
    if snapshot.get("orders_sent")!=0: errors.append("orders_must_be_zero")
    if snapshot.get("status") not in {"WAIT","READY","ANALYSIS_ONLY"}: errors.append("invalid_snapshot_status")
    try:
        if now_ms-_utc_ms(snapshot.get("timestamp"))>MAX_CACHE_AGE_MS: errors.append("snapshot_stale")
    except (ValueError,TypeError,OverflowError): errors.append("invalid_timestamp")
    return {"status":"PASS" if not errors else "REJECT","errors":errors,"signal_eligible":False}

def aggregate_readiness(results:list[Mapping[str,Any]])->dict:
    if not isinstance(results,list) or not results: return {"status":"WAIT","failed_checks":["no_checks"]}
    failed=[str(i) for i,r in enumerate(results) if not isinstance(r,Mapping) or r.get("status") not in {"PASS","READY","OK"}]
    return {"status":"READY" if not failed else "WAIT","failed_checks":failed,
      "signal_eligible":False,"execution_enabled":False,"orders_sent":0}
