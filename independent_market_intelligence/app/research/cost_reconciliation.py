"""Itemized, source-traceable cost reconciliation for paired OOS outcomes.

Net return is recomputed from gross return and explicit spread, commission,
slippage, and financing. Financing may be negative (credit); the other costs
must be non-negative. This validates arithmetic and lineage, not vendor truth.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
from typing import Any, Mapping, Sequence

from .baseline_bootstrap import PairedNetOutcome


def _timestamp(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("COST_TIMESTAMP_MISSING")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("COST_TIMESTAMP_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("COST_TIMESTAMP_TIMEZONE_REQUIRED")
    return parsed.astimezone(timezone.utc).isoformat()


@dataclass(frozen=True)
class CostedReturn:
    trade_id: str
    timestamp: str
    gross_return_bps: float
    spread_cost_bps: float
    commission_cost_bps: float
    slippage_cost_bps: float
    financing_cost_bps: float
    cost_model_id: str
    cost_model_version: str
    source_ids: tuple[str, ...]
    closed: bool

    def validate(self) -> None:
        if not self.trade_id.strip():
            raise ValueError("COST_TRADE_ID_MISSING")
        _timestamp(self.timestamp)
        values = (self.gross_return_bps, self.spread_cost_bps,
                  self.commission_cost_bps, self.slippage_cost_bps,
                  self.financing_cost_bps)
        if not all(isfinite(float(value)) for value in values):
            raise ValueError("COST_COMPONENT_NON_FINITE")
        if any(float(value) < 0 for value in (
            self.spread_cost_bps, self.commission_cost_bps, self.slippage_cost_bps
        )):
            raise ValueError("NON_FINANCING_COST_NEGATIVE")
        if not self.cost_model_id.strip() or not self.cost_model_version.strip():
            raise ValueError("COST_MODEL_PROVENANCE_MISSING")
        if not self.source_ids or any(not str(source).strip() for source in self.source_ids):
            raise ValueError("COST_SOURCE_PROVENANCE_MISSING")
        if self.closed is not True:
            raise ValueError("COST_OUTCOME_NOT_CLOSED")

    @property
    def net_return_bps(self) -> float:
        self.validate()
        return (float(self.gross_return_bps) - float(self.spread_cost_bps)
                - float(self.commission_cost_bps) - float(self.slippage_cost_bps)
                - float(self.financing_cost_bps))


def _parse_leg(raw: Any, *, side: str) -> CostedReturn:
    if not isinstance(raw, Mapping):
        raise ValueError(f"{side}_COST_LEG_MISSING")
    required = ("trade_id", "timestamp", "gross_return_bps", "spread_cost_bps",
                "commission_cost_bps", "slippage_cost_bps", "financing_cost_bps",
                "cost_model_id", "cost_model_version", "source_ids", "closed")
    missing = [key for key in required if key not in raw]
    if missing:
        raise ValueError(f"{side}_COST_FIELDS_MISSING:{','.join(missing)}")
    sources = raw["source_ids"]
    if not isinstance(sources, (list, tuple)):
        raise ValueError(f"{side}_COST_SOURCE_IDS_INVALID")
    try:
        result = CostedReturn(
            str(raw["trade_id"]), str(raw["timestamp"]),
            float(raw["gross_return_bps"]), float(raw["spread_cost_bps"]),
            float(raw["commission_cost_bps"]), float(raw["slippage_cost_bps"]),
            float(raw["financing_cost_bps"]), str(raw["cost_model_id"]),
            str(raw["cost_model_version"]), tuple(str(x) for x in sources),
            raw["closed"] is True)
    except (TypeError, ValueError, OverflowError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(("COST_", "NON_FINANCING_")):
            raise
        raise ValueError(f"{side}_COST_COMPONENT_INVALID") from exc
    result.validate()
    return result


def reconcile_costed_pairs(raw_pairs: Any) -> tuple[tuple[PairedNetOutcome, ...], dict[str, Any]]:
    """Recompute paired net outcomes and return an auditable reconciliation digest."""
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise ValueError("ITEMIZED_COST_LEDGER_MISSING")
    pair_ids: set[str] = set()
    trade_ids: set[tuple[str, str]] = set()
    paired: list[PairedNetOutcome] = []
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_pairs):
        if not isinstance(raw, Mapping):
            raise ValueError("COST_PAIR_INVALID")
        pair_id = str(raw.get("pair_id", "")).strip()
        if not pair_id:
            raise ValueError("COST_PAIR_ID_MISSING")
        if pair_id in pair_ids:
            raise ValueError("DUPLICATE_COST_PAIR_ID")
        pair_ids.add(pair_id)
        pair_time = _timestamp(raw.get("timestamp"))
        candidate = _parse_leg(raw.get("candidate"), side="CANDIDATE")
        baseline = _parse_leg(raw.get("baseline"), side="BASELINE")
        candidate_time, baseline_time = _timestamp(candidate.timestamp), _timestamp(baseline.timestamp)
        if candidate_time != pair_time or baseline_time != pair_time:
            raise ValueError("COST_PAIR_TIMESTAMP_MISMATCH")
        for side, leg in (("candidate", candidate), ("baseline", baseline)):
            identity = (side, leg.trade_id)
            if identity in trade_ids:
                raise ValueError("DUPLICATE_COST_TRADE_ID")
            trade_ids.add(identity)
        candidate_net, baseline_net = candidate.net_return_bps, baseline.net_return_bps
        for key, computed in (("candidate_declared_net_bps", candidate_net),
                              ("baseline_declared_net_bps", baseline_net)):
            if key in raw:
                declared = float(raw[key])
                if not isfinite(declared) or abs(declared - computed) > 1e-8:
                    raise ValueError(f"COST_NET_RECONCILIATION_MISMATCH:{key}")
        paired.append(PairedNetOutcome(pair_time, candidate_net, baseline_net))
        normalized.append({
            "pair_id": pair_id, "timestamp": pair_time,
            "candidate": {**candidate.__dict__, "net_return_bps": candidate_net},
            "baseline": {**baseline.__dict__, "net_return_bps": baseline_net},
        })
    timestamps = [row.timestamp for row in paired]
    if len(set(timestamps)) != len(timestamps):
        raise ValueError("DUPLICATE_COST_PAIR_TIMESTAMP")
    canonical = json.dumps(normalized, sort_keys=True, separators=(",", ":"),
                           allow_nan=False)
    return tuple(paired), {
        "pair_count": len(paired),
        "candidate_net_expectancy_bps": sum(x.candidate_net_bps for x in paired) / len(paired),
        "baseline_net_expectancy_bps": sum(x.baseline_net_bps for x in paired) / len(paired),
        "ledger_sha256": sha256(canonical.encode()).hexdigest(),
        "itemized_costs_present": True,
        "cost_arithmetic_recomputed": True,
        "source_authenticity_proven": False,
        "research_only": True,
    }



def verify_net_rows_match_costed(raw_net_rows: Sequence[PairedNetOutcome],
                                 costed_rows: Sequence[PairedNetOutcome],
                                 tolerance: float = 1e-8) -> bool:
    """Require every declared paired net return to equal the itemized recomputation."""
    if tolerance < 0 or len(raw_net_rows) != len(costed_rows) or not raw_net_rows:
        return False
    def key(row: PairedNetOutcome) -> str:
        return _timestamp(row.timestamp)
    try:
        raw = {key(row): row for row in raw_net_rows}
        costed = {key(row): row for row in costed_rows}
        if len(raw) != len(raw_net_rows) or len(costed) != len(costed_rows):
            return False
        if raw.keys() != costed.keys():
            return False
        return all(
            abs(float(raw[t].candidate_net_bps) - float(costed[t].candidate_net_bps)) <= tolerance
            and abs(float(raw[t].baseline_net_bps) - float(costed[t].baseline_net_bps)) <= tolerance
            for t in raw
        )
    except (TypeError, ValueError, OverflowError, AttributeError):
        return False
