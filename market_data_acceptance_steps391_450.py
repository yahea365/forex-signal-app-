"""Stages 391-450: offline evidence bundle, provider contract and MTF audit.
No network calls, credentials, signal generation, or order routing are performed.
"""
from __future__ import annotations
from pathlib import Path
from typing import Any, Iterable
from datetime import datetime, timezone
import hashlib, json, math

from research_evidence_governance_steps341_390 import (
    ALLOWED_SYMBOLS, ALLOWED_TF, _utc_ms, _finite_positive, verify_manifest
)

SHA256_LEN = 64
MAX_PROVIDER_PAYLOAD_BYTES = 5_000_000

def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def verify_dataset_evidence(manifest: dict[str, Any], path: str | Path) -> dict[str, Any]:
    p=Path(path)
    errors=[]
    if not isinstance(manifest,dict): return {"status":"REJECT","errors":["manifest_not_object"]}
    if manifest.get("schema_version") != 1: errors.append("unsupported_manifest_version")
    if manifest.get("symbol") not in ALLOWED_SYMBOLS: errors.append("unsupported_symbol")
    if manifest.get("timeframe") not in ALLOWED_TF: errors.append("unsupported_timeframe")
    if manifest.get("provenance_verified") is not True: errors.append("provenance_unverified")
    if manifest.get("live_data") is not False: errors.append("live_data_claim_not_allowed")
    if not p.is_file(): errors.append("dataset_missing")
    else:
        raw=p.read_bytes()
        if not raw: errors.append("dataset_empty")
        if manifest.get("file_name") != p.name: errors.append("filename_mismatch")
        if manifest.get("bytes") != len(raw): errors.append("size_mismatch")
        if manifest.get("sha256") != _sha(raw): errors.append("sha256_mismatch")
    return {"status":"PASS" if not errors else "REJECT","errors":errors,
            "signal_eligible":False,"execution_enabled":False}

def build_audit_bundle(manifest: dict[str,Any], manifest_path: str|Path,
                       dataset_path: str|Path, audit: dict[str,Any],
                       split: dict[str,Any]) -> dict[str,Any]:
    checks=verify_dataset_evidence(manifest,dataset_path)
    if not isinstance(audit,dict) or audit.get("status")!="PASS": checks["errors"].append("quote_audit_not_pass")
    if not isinstance(split,dict) or split.get("status")!="PASS" or split.get("overlap") is not False:
        checks["errors"].append("chronological_split_not_pass")
    mp=Path(manifest_path)
    if not mp.is_file(): checks["errors"].append("manifest_file_missing")
    else:
        try:
            stored=json.loads(mp.read_text(encoding="utf-8"))
            if stored != manifest: checks["errors"].append("manifest_file_content_mismatch")
        except (ValueError, OSError): checks["errors"].append("manifest_file_invalid")
    return {"status":"PASS" if not checks["errors"] else "REJECT",
            "manifest_sha256":_sha(json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()),
            "dataset_sha256":manifest.get("sha256"),"audit_status":audit.get("status") if isinstance(audit,dict) else None,
            "split_status":split.get("status") if isinstance(split,dict) else None,
            "errors":checks["errors"],"reproducible":not bool(checks["errors"]),
            "signal_eligible":False,"execution_enabled":False,"orders_sent":0}

def validate_provider_contract(payload: Any, *, expected_symbol: str,
                               expected_timeframe: str, now_ms: int,
                               max_age_ms: int, max_future_skew_ms: int=5000) -> dict[str,Any]:
    errors=[]
    if expected_symbol not in ALLOWED_SYMBOLS: errors.append("unsupported_symbol")
    if expected_timeframe not in ALLOWED_TF: errors.append("unsupported_timeframe")
    if isinstance(payload,dict):
        raw=json.dumps(payload,default=str).encode()
        if len(raw)>MAX_PROVIDER_PAYLOAD_BYTES: errors.append("payload_too_large")
        if payload.get("symbol") != expected_symbol: errors.append("symbol_mismatch")
        if payload.get("timeframe") != expected_timeframe: errors.append("timeframe_mismatch")
        try:
            ts=_utc_ms(payload.get("timestamp"))
            if ts > now_ms + max_future_skew_ms: errors.append("timestamp_in_future")
            if now_ms-ts > max_age_ms: errors.append("stale_quote")
        except (ValueError,TypeError): errors.append("invalid_timestamp")
        if not _finite_positive(payload.get("bid")) or not _finite_positive(payload.get("ask")):
            errors.append("invalid_bid_ask")
        elif payload["ask"] < payload["bid"]: errors.append("crossed_market")
        if payload.get("provider_request_id") is None: errors.append("request_id_missing")
    else: errors.append("payload_not_object")
    return {"status":"PASS" if not errors else "REJECT","errors":errors,
            "trusted_provider":False,"signal_eligible":False,"execution_enabled":False}

def audit_multitimeframe(frames: dict[str,Iterable[dict[str,Any]]], *,
                         symbol: str, required: tuple[str,...]=( "M5","M15","H1")) -> dict[str,Any]:
    errors=[]
    if symbol not in ALLOWED_SYMBOLS: errors.append("unsupported_symbol")
    if not isinstance(frames,dict): return {"status":"REJECT","errors":["frames_not_object"],"signal_eligible":False}
    normalized={}
    for tf in required:
        rows=frames.get(tf)
        if tf not in ALLOWED_TF: errors.append("unsupported_timeframe:"+str(tf)); continue
        if rows is None: errors.append("timeframe_missing:"+tf); continue
        stamps=[]
        try:
            for row in rows:
                if not isinstance(row,dict) or row.get("symbol") not in (symbol,symbol.replace("/","")):
                    raise ValueError("symbol_mismatch")
                stamps.append(_utc_ms(row.get("timestamp")))
            if not stamps: raise ValueError("empty_timeframe")
            if any(b<=a for a,b in zip(stamps,stamps[1:])): raise ValueError("timestamps_not_increasing")
            normalized[tf]=stamps
        except (ValueError,TypeError) as e: errors.append(tf+":"+str(e))
    # Exact common closed-bar timestamps only; no interpolation or forward fill.
    common=set.intersection(*(set(v) for v in normalized.values())) if len(normalized)==len(required) and normalized else set()
    if not common: errors.append("no_exact_common_timestamps")
    return {"status":"PASS" if not errors else "REJECT","errors":errors,
            "common_timestamp_count":len(common),"timeframes":list(normalized),
            "interpolation":False,"forward_fill":False,"signal_eligible":False,
            "execution_enabled":False}

def provider_request_policy(*, timeout_seconds: float, max_attempts: int,
                            retryable_statuses: Iterable[int]=(408,429,500,502,503,504),
                            idempotent: bool=True) -> dict[str,Any]:
    if not isinstance(timeout_seconds,(int,float)) or isinstance(timeout_seconds,bool) or not math.isfinite(timeout_seconds) or not 0.1<=timeout_seconds<=30:
        raise ValueError("invalid_timeout")
    if isinstance(max_attempts,bool) or not isinstance(max_attempts,int) or not 1<=max_attempts<=3:
        raise ValueError("invalid_attempts")
    statuses=list(retryable_statuses)
    if any(isinstance(s,bool) or not isinstance(s,int) or not 100<=s<=599 for s in statuses):
        raise ValueError("invalid_http_status")
    return {"timeout_seconds":float(timeout_seconds),"max_attempts":max_attempts,
            "retryable_statuses":sorted(set(statuses)),"retry_allowed":bool(idempotent),
            "backoff":"bounded_exponential_with_jitter","credential_logging":False,
            "execution_enabled":False}

def safe_provider_error(status_code: int|None, error_code: str|None) -> dict[str,Any]:
    allowed={"TIMEOUT","RATE_LIMITED","UNAVAILABLE","AUTH_FAILED","INVALID_RESPONSE","NETWORK_ERROR"}
    code=error_code if error_code in allowed else "PROVIDER_ERROR"
    return {"status_code":status_code if isinstance(status_code,int) and 100<=status_code<=599 else None,
            "error_code":code,"raw_body_included":False,"credentials_included":False,
            "signal_eligible":False,"execution_enabled":False}
