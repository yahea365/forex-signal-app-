"""Stages 341-390: offline market-evidence audit and research readiness.

No network access, provider authentication, signal generation, or order routing.
All imported material remains offline evidence until independently verified.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
import csv, hashlib, json, math

ALLOWED_SYMBOLS = {"EUR/USD", "GBP/USD"}
ALLOWED_TF = {"M5", "M15", "H1", "H4", "D1"}

def _finite_positive(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) and v > 0

def _utc_ms(v: Any) -> int:
    if isinstance(v, bool): raise ValueError("invalid_timestamp")
    if isinstance(v, int) and v >= 0: return v
    if not isinstance(v, str): raise ValueError("invalid_timestamp")
    s=v.strip()
    if not s: raise ValueError("invalid_timestamp")
    try:
        dt=datetime.fromisoformat(s[:-1]+"+00:00" if s.endswith(("Z","z")) else s)
    except ValueError as e: raise ValueError("invalid_timestamp") from e
    if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError("timezone_required")
    return int(dt.astimezone(timezone.utc).timestamp()*1000)

def audit_quote_rows(rows: Iterable[dict[str, Any]], *, symbol: str,
                     max_spread_pips: float, pip_size: float=0.0001,
                     max_gap_ms: int|None=None) -> dict[str, Any]:
    """Strictly audit normalized bid/ask rows; does not repair or fill gaps."""
    if symbol not in ALLOWED_SYMBOLS: raise ValueError("unsupported_symbol")
    if not _finite_positive(max_spread_pips) or not _finite_positive(pip_size):
        raise ValueError("invalid_spread_threshold")
    if max_gap_ms is not None and (isinstance(max_gap_ms,bool) or not isinstance(max_gap_ms,int) or max_gap_ms<1):
        raise ValueError("invalid_max_gap_ms")
    accepted=[]; rejected=[]; seen=set(); previous=None; gaps=[]
    for i,row in enumerate(rows):
        try:
            if not isinstance(row,dict): raise ValueError("row_not_object")
            if row.get("symbol") not in (symbol, symbol.replace("/","")): raise ValueError("symbol_mismatch")
            ts=_utc_ms(row.get("source_timestamp_ms",row.get("source_timestamp")))
            bid,ask=row.get("bid"),row.get("ask")
            if not _finite_positive(bid) or not _finite_positive(ask) or ask<bid: raise ValueError("invalid_bid_ask")
            if ts in seen: raise ValueError("duplicate_timestamp")
            if previous is not None and ts<previous: raise ValueError("out_of_order_timestamp")
            spread=(float(ask)-float(bid))/pip_size
            if spread>max_spread_pips: raise ValueError("spread_above_limit")
            if previous is not None and max_gap_ms is not None and ts-previous>max_gap_ms:
                gaps.append({"after_ms":previous,"before_ms":ts,"gap_ms":ts-previous})
            seen.add(ts); previous=ts
            accepted.append({"ts":ts,"bid":float(bid),"ask":float(ask),"mid":(float(bid)+float(ask))/2,"spread_pips":spread})
        except (ValueError,TypeError,OverflowError) as e:
            rejected.append({"index":i,"reason":str(e)})
    return {"status":"PASS" if accepted and not rejected else "REJECT",
            "symbol":symbol,"accepted":len(accepted),"rejected":len(rejected),
            "gaps":gaps,"rows":accepted if not rejected else [],
            "signal_eligible":False,"execution_enabled":False}

def dataset_manifest(path: str|Path, *, symbol: str, timeframe: str,
                     source_label: str, provenance_verified: bool=False) -> dict[str,Any]:
    p=Path(path)
    if symbol not in ALLOWED_SYMBOLS: raise ValueError("unsupported_symbol")
    if timeframe not in ALLOWED_TF: raise ValueError("unsupported_timeframe")
    if not isinstance(source_label,str) or not source_label.strip() or len(source_label)>100:
        raise ValueError("source_label_required")
    raw=p.read_bytes()
    if not raw: raise ValueError("empty_dataset")
    return {"schema_version":1,"file_name":p.name,"sha256":hashlib.sha256(raw).hexdigest(),
            "bytes":len(raw),"symbol":symbol,"timeframe":timeframe,
            "source_label":source_label.strip(),
            "provenance_verified":bool(provenance_verified),
            "evidence_status":"VERIFIED" if provenance_verified else "UNVERIFIED",
            "live_data":False,"signal_eligible":False,"execution_enabled":False}

def chronological_walk_forward(timestamps: Iterable[Any], *, train_fraction: float=.6,
                               validation_fraction: float=.2, min_each: int=20) -> dict[str,Any]:
    """Create contiguous chronological index partitions; never shuffle."""
    if not (isinstance(train_fraction,(int,float)) and not isinstance(train_fraction,bool)
            and math.isfinite(train_fraction) and 0<train_fraction<1): raise ValueError("invalid_train_fraction")
    if not (isinstance(validation_fraction,(int,float)) and not isinstance(validation_fraction,bool)
            and math.isfinite(validation_fraction) and 0<validation_fraction<1
            and train_fraction+validation_fraction<1): raise ValueError("invalid_validation_fraction")
    ts=[_utc_ms(x) for x in timestamps]
    if any(b<=a for a,b in zip(ts,ts[1:])): raise ValueError("timestamps_must_be_strictly_increasing")
    n=len(ts); a=int(n*train_fraction); b=a+int(n*validation_fraction)
    if min_each<1 or a<min_each or b-a<min_each or n-b<min_each:
        return {"status":"INSUFFICIENT_SAMPLE","counts":{"train":a,"validation":b-a,"test":n-b},
                "signal_eligible":False}
    parts={"train":(0,a),"validation":(a,b),"test":(b,n)}
    ranges={k:{"start_index":lo,"end_index_exclusive":hi,
               "start_timestamp_ms":ts[lo],"end_timestamp_ms":ts[hi-1]} for k,(lo,hi) in parts.items()}
    return {"status":"PASS","counts":{k:hi-lo for k,(lo,hi) in parts.items()},
            "ranges":ranges,"shuffled":False,"overlap":False,
            "locked_test_used_for_selection":False,"signal_eligible":False}

def evaluate_research_gate(*, data_audit:dict[str,Any], manifest:dict[str,Any],
                           split:dict[str,Any], cost_model_verified:bool,
                           independent_source_verified:bool) -> dict[str,Any]:
    reasons=[]
    if data_audit.get("status")!="PASS": reasons.append("DATA_AUDIT_FAILED")
    if manifest.get("provenance_verified") is not True: reasons.append("PROVENANCE_UNVERIFIED")
    if split.get("status")!="PASS" or split.get("overlap") is not False: reasons.append("SPLIT_NOT_VALID")
    if cost_model_verified is not True: reasons.append("BROKER_COSTS_UNVERIFIED")
    if independent_source_verified is not True: reasons.append("INDEPENDENT_SOURCE_UNVERIFIED")
    return {"status":"READY_FOR_OFFLINE_RESEARCH" if not reasons else "RESEARCH_HOLD",
            "reasons":reasons,"live_forward_paper":False,"signal_eligible":False,
            "execution_enabled":False,"orders_sent":0}

def paper_observation_record(*, signal_id:str, symbol:str, observed_at:Any,
                             direction:str, evidence_hash:str) -> dict[str,Any]:
    """Create a passive observation record; deliberately has no order fields."""
    if not isinstance(signal_id,str) or not signal_id.strip(): raise ValueError("signal_id_required")
    if symbol not in ALLOWED_SYMBOLS: raise ValueError("unsupported_symbol")
    if direction not in {"BUY","SELL","WAIT"}: raise ValueError("invalid_direction")
    if not isinstance(evidence_hash,str) or len(evidence_hash)!=64 or any(c not in "0123456789abcdef" for c in evidence_hash.lower()):
        raise ValueError("invalid_evidence_hash")
    return {"schema_version":1,"signal_id":signal_id.strip(),"symbol":symbol,
            "observed_at_utc_ms":_utc_ms(observed_at),"direction":direction,
            "evidence_sha256":evidence_hash.lower(),"record_type":"PASSIVE_SIGNAL_OBSERVATION",
            "order_created":False,"order_sent":False,"execution_enabled":False}

def verify_manifest(manifest:dict[str,Any], path:str|Path) -> bool:
    p=Path(path)
    return (isinstance(manifest,dict) and p.is_file()
            and manifest.get("sha256")==hashlib.sha256(p.read_bytes()).hexdigest()
            and manifest.get("bytes")==p.stat().st_size)
