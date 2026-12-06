"""Steps 122-132: versioned paper decisions, quote ledger and research governance.
Research/audit only. No broker connection, signals or order execution.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable
import json, math, os

SYMBOLS = {"EUR/USD", "GBP/USD"}
SIDES = {"BUY", "SELL"}
STATUSES = {"CANDIDATE", "WAIT", "INVALID_DATA", "EXPIRED", "CANCELLED"}
HORIZONS = {"SCALP_M5", "SCALP_M15", "SWING_H1", "SWING_H4", "SWING_D1"}
GENESIS = "0" * 64

def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
def digest(obj: Any) -> str: return sha256(canonical(obj)).hexdigest()
def _int(v, name):
    if isinstance(v, bool) or not isinstance(v, int) or v <= 0: raise ValueError(f"{name} must be a positive integer")
def _finite(v, name, minimum=None):
    if isinstance(v, bool) or not isinstance(v, (int,float)) or not math.isfinite(v): raise ValueError(f"{name} must be finite numeric")
    if minimum is not None and v < minimum: raise ValueError(f"{name} below minimum")

@dataclass(frozen=True)
class PaperDecision:
    decision_id: str
    observed_at_ms: int
    symbol: str
    status: str
    side: str | None
    horizon: str
    expiry_at_ms: int
    snapshot_fingerprint: str
    stop_price: float | None = None
    target_price: float | None = None
    context: dict[str, Any] | None = None
    schema_version: int = 1
    def validate(self):
        if not isinstance(self.decision_id,str) or not self.decision_id.strip(): raise ValueError("decision_id required")
        _int(self.observed_at_ms,"observed_at_ms"); _int(self.expiry_at_ms,"expiry_at_ms")
        if self.expiry_at_ms <= self.observed_at_ms: raise ValueError("expiry must follow observation")
        if self.symbol not in SYMBOLS or self.status not in STATUSES or self.horizon not in HORIZONS: raise ValueError("unsupported decision field")
        if self.status == "CANDIDATE" and self.side not in SIDES: raise ValueError("candidate requires BUY/SELL side")
        if self.status != "CANDIDATE" and self.side not in SIDES | {None}: raise ValueError("invalid side")
        if not isinstance(self.snapshot_fingerprint,str) or len(self.snapshot_fingerprint)!=64 or any(c not in "0123456789abcdef" for c in self.snapshot_fingerprint): raise ValueError("snapshot_fingerprint must be lowercase SHA-256")
        if self.schema_version != 1: raise ValueError("unsupported schema_version")
        for name, value in (("stop_price",self.stop_price),("target_price",self.target_price)):
            if value is not None: _finite(value,name,0.0)
        # Context must be canonical JSON (reject NaN, custom objects and excessive payload).
        try: encoded=canonical(self.context or {})
        except (TypeError, ValueError) as e: raise ValueError("context must be finite JSON data") from e
        if len(encoded)>16_384: raise ValueError("context exceeds 16KB")

class HashLedger:
    """Append-only hash chained JSONL ledger. A single writer per file is required."""
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        a=self.verify(); self.count=a["count"]; self.last_hash=a["last_hash"]
        self.ids=set(a["ids"]); self.last_ts=a["last_ts"]
    def append(self, payload: dict[str,Any], record_id: str, timestamp_ms: int):
        _int(timestamp_ms,"timestamp_ms")
        if not isinstance(record_id,str) or not record_id.strip() or record_id in self.ids: raise ValueError("record id must be unique")
        if self.last_ts is not None and timestamp_ms < self.last_ts: raise ValueError("ledger timestamps must be chronological")
        body={"ledger_schema_version":1,"sequence":self.count+1,"record_id":record_id,"timestamp_ms":timestamp_ms,"payload":payload,"previous_hash":self.last_hash}
        row={**body,"record_hash":digest(body)}
        with self.path.open("ab") as f: f.write(canonical(row)+b"\n"); f.flush(); os.fsync(f.fileno())
        self.count+=1; self.last_hash=row["record_hash"]; self.ids.add(record_id); self.last_ts=timestamp_ms
        return row
    def verify(self):
        rows=[]
        if self.path.exists():
            raw=self.path.read_bytes()
            if raw and not raw.endswith(b"\n"): raise ValueError("incomplete trailing ledger record")
            for i,line in enumerate(raw.splitlines(),1):
                try: row=json.loads(line)
                except Exception as e: raise ValueError(f"invalid JSON line {i}") from e
                body={k:v for k,v in row.items() if k!="record_hash"}
                if row.get("record_hash")!=digest(body): raise ValueError(f"hash mismatch line {i}")
                if row.get("sequence")!=i or row.get("previous_hash")!=(rows[-1]["record_hash"] if rows else GENESIS): raise ValueError(f"chain mismatch line {i}")
                if rows and row.get("timestamp_ms",0)<rows[-1]["timestamp_ms"]: raise ValueError(f"timestamp regression line {i}")
                if any(x["record_id"]==row.get("record_id") for x in rows): raise ValueError(f"duplicate id line {i}")
                rows.append(row)
        return {"valid":True,"count":len(rows),"last_hash":rows[-1]["record_hash"] if rows else GENESIS,"last_ts":rows[-1]["timestamp_ms"] if rows else None,"ids":[r["record_id"] for r in rows],"orders_sent":0,"execution_enabled":False}

class DecisionLedger(HashLedger):
    def append_decision(self, decision: PaperDecision):
        decision.validate(); payload=asdict(decision)
        return self.append(payload,decision.decision_id,decision.observed_at_ms)
    def decisions(self):
        self.verify(); out=[]
        for line in self.path.read_text(encoding="utf-8").splitlines() if self.path.exists() else []:
            row=json.loads(line); p=row["payload"]
            # Revalidate on read; unknown versions fail closed.
            d=PaperDecision(**p); d.validate(); out.append(d)
        return out

@dataclass(frozen=True)
class QuoteRecord:
    quote_id: str
    symbol: str
    provider: str
    source_timestamp_ms: int
    received_timestamp_ms: int
    sequence: int
    bid: float
    ask: float
    def validate(self):
        if not self.quote_id or self.symbol not in SYMBOLS or not isinstance(self.provider,str) or not self.provider.strip(): raise ValueError("invalid quote identity/provider")
        _int(self.source_timestamp_ms,"source_timestamp_ms"); _int(self.received_timestamp_ms,"received_timestamp_ms"); _int(self.sequence,"sequence")
        if self.received_timestamp_ms < self.source_timestamp_ms: raise ValueError("receipt precedes source timestamp")
        _finite(self.bid,"bid",0); _finite(self.ask,"ask",0)
        if self.bid>self.ask: raise ValueError("crossed market")

class QuoteLedger(HashLedger):
    def append_quote(self,q: QuoteRecord):
        q.validate()
        audit=self.verify()
        if audit["count"] and q.sequence != audit["count"]+1: raise ValueError("quote sequence must be contiguous")
        if not audit["count"] and q.sequence != 1: raise ValueError("first quote sequence must be 1")
        return self.append(asdict(q),q.quote_id,q.source_timestamp_ms)
    def quotes(self):
        self.verify(); out=[]
        for line in self.path.read_text(encoding="utf-8").splitlines() if self.path.exists() else []:
            p=json.loads(line)["payload"]; q=QuoteRecord(**p); q.validate(); out.append(q)
        return out

def coverage_report(quotes: Iterable[QuoteRecord], decisions: Iterable[PaperDecision], *, now_ms: int, max_age_ms: int=30_000):
    _int(now_ms,"now_ms"); _int(max_age_ms,"max_age_ms")
    qs=list(quotes); ds=list(decisions)
    for q in qs: q.validate()
    for d in ds: d.validate()
    fresh=[q for q in qs if 0 <= now_ms-q.received_timestamp_ms <= max_age_ms]
    return {"quote_count":len(qs),"fresh_quote_count":len(fresh),"stale_quote_count":len(qs)-len(fresh),"symbols_seen":sorted({q.symbol for q in qs}),"providers_seen":sorted({q.provider for q in qs}),"decision_count":len(ds),"candidate_count":sum(d.status=="CANDIDATE" for d in ds),"wait_count":sum(d.status=="WAIT" for d in ds),"invalid_or_terminal_count":sum(d.status in {"INVALID_DATA","EXPIRED","CANCELLED"} for d in ds),"coverage_status":"DATA_PRESENT_NOT_AUTHENTICATED" if qs else "NO_QUOTES","orders_sent":0,"execution_enabled":False}

def research_manifest(dataset_id: str, train_ids: list[str], validation_ids: list[str], locked_test_ids: list[str] | None=None):
    """Create auditable split manifest; no Locked Test records are accepted for tuning."""
    if not dataset_id.strip(): raise ValueError("dataset_id required")
    locked_test_ids=locked_test_ids or []
    groups=[set(train_ids),set(validation_ids),set(locked_test_ids)]
    if any(not isinstance(x,str) or not x for g in groups for x in g): raise ValueError("split IDs must be non-empty strings")
    if groups[0]&groups[1] or groups[0]&groups[2] or groups[1]&groups[2]: raise ValueError("data split overlap")
    return {"schema_version":1,"dataset_id":dataset_id,"train_ids":sorted(groups[0]),"validation_ids":sorted(groups[1]),"locked_test_ids":sorted(groups[2]),"locked_test_usage":"FINAL_REPORT_ONLY_NO_TUNING","manifest_sha256":digest({"dataset_id":dataset_id,"train":sorted(groups[0]),"validation":sorted(groups[1]),"locked_test":sorted(groups[2])})}

def export_audit_json(report: dict[str,Any], path: str|Path):
    safe={**report,"orders_sent":0,"execution_enabled":False}
    Path(path).write_bytes(canonical(safe)+b"\n"); return digest(safe)

def runtime_readiness(*, quotes_authenticated: bool, broker_costs_configured: bool, forward_paper_observations: int, strategy_approved: bool=False):
    if isinstance(forward_paper_observations,bool) or not isinstance(forward_paper_observations,int) or forward_paper_observations<0: raise ValueError("invalid observation count")
    blockers=[]
    if not quotes_authenticated: blockers.append("QUOTE_SOURCE_NOT_AUTHENTICATED")
    if not broker_costs_configured: blockers.append("BROKER_COSTS_NOT_CONFIGURED")
    if forward_paper_observations==0: blockers.append("NO_FORWARD_PAPER_OBSERVATIONS")
    if not strategy_approved: blockers.append("NO_STRATEGY_APPROVED")
    return {"status":"READY_FOR_REVIEW" if not blockers else "RESEARCH_HOLD","blockers":blockers,"orders_sent":0,"execution_enabled":False}
