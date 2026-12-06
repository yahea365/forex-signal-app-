"""Steps 112-121: deterministic, future-safe Forward-Paper replay and audit.

Research/evaluation only. No signal generation, broker connection, or order execution.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Iterable
from math import isfinite
import hashlib, json

ALLOWED_SYMBOLS = {"EUR/USD", "GBP/USD"}
PIP_SIZE = {"EUR/USD": 0.0001, "GBP/USD": 0.0001}

@dataclass(frozen=True)
class Quote:
    timestamp_ms: int
    symbol: str
    bid: float
    ask: float
    quote_id: str
    provider: str = "UNVERIFIED"
    received_at_ms: int | None = None

    def validate(self) -> None:
        if self.symbol not in ALLOWED_SYMBOLS: raise ValueError("unsupported symbol")
        if isinstance(self.timestamp_ms, bool) or not isinstance(self.timestamp_ms, int) or self.timestamp_ms <= 0: raise ValueError("invalid quote timestamp")
        if not self.quote_id: raise ValueError("quote_id required")
        if any(isinstance(x, bool) or not isinstance(x, (int,float)) or not isfinite(x) or x <= 0 for x in (self.bid,self.ask)): raise ValueError("invalid bid/ask")
        if self.bid > self.ask: raise ValueError("crossed quote")
        if self.received_at_ms is not None and self.received_at_ms < self.timestamp_ms: raise ValueError("receipt precedes source timestamp")

@dataclass(frozen=True)
class Candidate:
    observation_id: str
    timestamp_ms: int
    symbol: str
    side: str
    expiry_ms: int
    fingerprint: str
    status: str = "CANDIDATE"

    def validate(self) -> None:
        if not self.observation_id or self.symbol not in ALLOWED_SYMBOLS: raise ValueError("invalid candidate identity")
        if self.side not in {"BUY", "SELL"}: raise ValueError("side must be BUY or SELL")
        if self.status not in {"CANDIDATE", "WAIT", "INVALID_DATA", "EXPIRED", "CANCELLED"}: raise ValueError("invalid status")
        if self.timestamp_ms <= 0 or self.expiry_ms <= self.timestamp_ms: raise ValueError("invalid candidate time window")
        if len(self.fingerprint) != 64: raise ValueError("fingerprint must be SHA-256")

@dataclass(frozen=True)
class CostModel:
    commission_pips_round_trip: float = 0.0
    slippage_pips_round_trip: float = 0.0
    extra_cost_pips: float = 0.0
    def validate(self):
        for v in asdict(self).values():
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not isfinite(v) or v < 0: raise ValueError("costs must be finite and non-negative")

class ForwardPaperReplay:
    """Use only quotes with source timestamps strictly after observation time."""
    def __init__(self, *, max_quote_age_ms: int = 30_000, costs: CostModel | None = None):
        if max_quote_age_ms < 1: raise ValueError("max_quote_age_ms must be positive")
        self.max_quote_age_ms=max_quote_age_ms; self.costs=costs or CostModel(); self.costs.validate()

    def evaluate(self, candidate: Candidate, quotes: Iterable[Quote]) -> dict[str,Any]:
        candidate.validate(); rows=list(quotes)
        for q in rows: q.validate()
        rows=[q for q in rows if q.symbol==candidate.symbol]
        # Step 112: strict look-ahead boundary. Equal/earlier timestamps are never eligible.
        eligible=[q for q in rows if candidate.timestamp_ms < q.timestamp_ms <= candidate.expiry_ms]
        eligible.sort(key=lambda q:(q.timestamp_ms,q.quote_id))
        base={"observation_id":candidate.observation_id,"symbol":candidate.symbol,"side":candidate.side,
              "observation_timestamp_ms":candidate.timestamp_ms,"expiry_ms":candidate.expiry_ms,
              "candidate_fingerprint":candidate.fingerprint,"orders_sent":0,"execution_enabled":False}
        # Steps 113-114: preserve all non-candidate states and missing quote outcomes.
        if candidate.status != "CANDIDATE": return {**base,"outcome_status":"NOT_EVALUATED","reason":candidate.status,"gross_pips":None,"net_pips":None}
        if not eligible: return {**base,"outcome_status":"UNRESOLVED","reason":"NO_POST_OBSERVATION_QUOTE","gross_pips":None,"net_pips":None}
        entry=eligible[0]
        # Step 115: quote freshness and temporal integrity.
        if entry.timestamp_ms-candidate.timestamp_ms > self.max_quote_age_ms:
            return {**base,"outcome_status":"UNRESOLVED","reason":"ENTRY_QUOTE_STALE","entry_quote_id":entry.quote_id,"gross_pips":None,"net_pips":None}
        exit_rows=[q for q in eligible if q.timestamp_ms >= candidate.expiry_ms]
        if not exit_rows:
            return {**base,"outcome_status":"UNRESOLVED","reason":"NO_QUOTE_AT_OR_AFTER_EXPIRY","entry_quote_id":entry.quote_id,"gross_pips":None,"net_pips":None}
        exitq=exit_rows[0]
        # Step 116: executable-side marking (BUY enters ask/exits bid; SELL inverse).
        entry_px=entry.ask if candidate.side=="BUY" else entry.bid
        exit_px=exitq.bid if candidate.side=="BUY" else exitq.ask
        gross=((exit_px-entry_px) if candidate.side=="BUY" else (entry_px-exit_px))/PIP_SIZE[candidate.symbol]
        # Steps 117-118: explicit round-trip costs, no hidden spread subtraction (already in bid/ask).
        cost=self.costs.commission_pips_round_trip+self.costs.slippage_pips_round_trip+self.costs.extra_cost_pips
        net=gross-cost
        return {**base,"outcome_status":"EVALUATED","reason":"OK","entry_quote_id":entry.quote_id,
                "entry_timestamp_ms":entry.timestamp_ms,"entry_bid":entry.bid,"entry_ask":entry.ask,
                "entry_spread_pips":(entry.ask-entry.bid)/PIP_SIZE[candidate.symbol],
                "exit_quote_id":exitq.quote_id,"exit_timestamp_ms":exitq.timestamp_ms,
                "exit_bid":exitq.bid,"exit_ask":exitq.ask,"gross_pips":round(gross,5),
                "costs_pips":round(cost,5),"net_pips":round(net,5),"cost_model":asdict(self.costs),
                "provider_labels":[entry.provider,exitq.provider]}

# Step 119: deterministic digest for reproducible replay outputs.
def replay_digest(results: list[dict[str,Any]]) -> str:
    raw=json.dumps(results,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()

# Step 120: descriptive quality summary; unresolved and WAIT states remain visible.
def summarize_replay(results: list[dict[str,Any]]) -> dict[str,Any]:
    evaluated=[r for r in results if r.get("outcome_status")=="EVALUATED"]
    nets=[r["net_pips"] for r in evaluated]
    return {"total_observations":len(results),"evaluated":len(evaluated),
            "unresolved":sum(r.get("outcome_status")=="UNRESOLVED" for r in results),
            "not_evaluated":sum(r.get("outcome_status")=="NOT_EVALUATED" for r in results),
            "positive_net":sum(x>0 for x in nets),"negative_net":sum(x<0 for x in nets),
            "zero_net":sum(x==0 for x in nets),"mean_net_pips":(round(sum(nets)/len(nets),5) if nets else None),
            "orders_sent":0,"execution_enabled":False}

# Step 121: machine-readable audit envelope; intentionally not a profitability gate.
def build_audit(results: list[dict[str,Any]]) -> dict[str,Any]:
    return {"schema_version":1,"summary":summarize_replay(results),"replay_sha256":replay_digest(results),
            "limitations":["synthetic/local replay is not live-feed verification","provider labels are not proof of authenticity",
                          "no statistical significance or profitability claim","not a permission for real-money use"]}
