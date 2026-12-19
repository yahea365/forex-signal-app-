"""Shadow outcomes, opportunity diagnostics, and conservative context-local tool adaptation."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from hashlib import sha256
from math import sqrt
from typing import Any, Mapping, Sequence

FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")


@dataclass(frozen=True)
class ShadowOutcome:
    outcome_id: str
    candidate_id: str
    snapshot_id: str
    family: str
    symbol: str
    session: str
    regime: str
    tool_id: str
    entry_time: str
    exit_time: str
    result: str
    gross_return_bps: float
    spread_bps: float
    commission_bps: float
    slippage_bps: float
    swap_bps: float
    is_oos: bool
    closed: bool
    preregistration_id: str
    source_ids: tuple[str, ...]

    @property
    def net_return_bps(self) -> float:
        return self.gross_return_bps - self.spread_bps - self.commission_bps - self.slippage_bps - self.swap_bps

    def validate(self) -> None:
        if self.family not in FAMILIES:
            raise ValueError("Unknown family")
        required = (self.outcome_id, self.candidate_id, self.snapshot_id, self.symbol,
                    self.session, self.regime, self.tool_id, self.entry_time,
                    self.exit_time, self.preregistration_id)
        if not all(required) or not self.source_ids:
            raise ValueError("Outcome missing identity/provenance")
        if not self.closed:
            raise ValueError("Only closed outcomes enter performance ledger")
        if not self.is_oos:
            raise ValueError("Only out-of-sample outcomes enter performance ledger")
        if self.exit_time < self.entry_time:
            raise ValueError("Exit timestamp precedes entry")


class ShadowPerformanceLedger:
    """Append-only logical ledger with duplicate rejection and context stratification."""

    def __init__(self) -> None:
        self._outcomes: dict[str, ShadowOutcome] = {}

    def record(self, outcome: ShadowOutcome) -> bool:
        outcome.validate()
        if outcome.outcome_id in self._outcomes:
            return False
        self._outcomes[outcome.outcome_id] = outcome
        return True

    def query(self, family: str, symbol: str, session: str, regime: str,
              tool_id: str | None = None) -> list[ShadowOutcome]:
        if family not in FAMILIES:
            raise ValueError("Unknown family")
        return [o for o in self._outcomes.values()
                if (o.family, o.symbol, o.session, o.regime) == (family, symbol, session, regime)
                and (tool_id is None or o.tool_id == tool_id)]

    def summarize(self, outcomes: Sequence[ShadowOutcome]) -> dict[str, float]:
        if not outcomes:
            return {"n": 0, "win_rate": 0.0, "mean_net_bps": 0.0,
                    "profit_factor": 0.0, "expectancy_bps": 0.0}
        returns = [o.net_return_bps for o in outcomes]
        wins = [x for x in returns if x > 0]
        losses = [x for x in returns if x < 0]
        gross_win, gross_loss = sum(wins), abs(sum(losses))
        return {"n": float(len(returns)), "win_rate": len(wins)/len(returns),
                "mean_net_bps": sum(returns)/len(returns),
                "profit_factor": gross_win/gross_loss if gross_loss else (float("inf") if gross_win else 0.0),
                "expectancy_bps": sum(returns)/len(returns)}


@dataclass(frozen=True)
class OpportunityRecord:
    opportunity_id: str
    family: str
    symbol: str
    session: str
    regime: str
    snapshot_id: str
    source_candidate_id: str
    disposition: str  # ACCEPTED, REJECTED, MISSED, WEAK_ACCEPTED
    reason_code: str
    later_outcome_bps: float | None = None
    outcome_is_oos: bool = False
    closed: bool = False

    def validate(self) -> None:
        if self.family not in FAMILIES or not all((self.opportunity_id, self.symbol,
            self.session, self.regime, self.snapshot_id, self.source_candidate_id)):
            raise ValueError("Opportunity needs complete context and identity")
        if self.disposition not in ("ACCEPTED", "REJECTED", "MISSED", "WEAK_ACCEPTED"):
            raise ValueError("Unknown disposition")


def audit_opportunities(records: Sequence[OpportunityRecord]) -> dict[str, Any]:
    """Report supply, rejection reasons, and later OOS outcomes; never vetoes candidates."""
    for r in records:
        r.validate()
    by_family: dict[str, dict[str, int]] = {}
    reasons: dict[str, int] = {}
    missed_followups = []
    weak_followups = []
    for r in records:
        row = by_family.setdefault(r.family, {"seen": 0, "accepted": 0, "rejected": 0,
            "missed": 0, "weak_accepted": 0})
        row["seen"] += 1
        row[r.disposition.lower()] += 1
        if r.disposition == "REJECTED":
            reasons[r.reason_code] = reasons.get(r.reason_code, 0) + 1
        if r.closed and r.outcome_is_oos and r.later_outcome_bps is not None:
            if r.disposition == "MISSED":
                missed_followups.append(r.later_outcome_bps)
            elif r.disposition == "WEAK_ACCEPTED":
                weak_followups.append(r.later_outcome_bps)
    return {"by_family": by_family, "rejection_reasons": reasons,
            "missed_closed_oos_n": len(missed_followups),
            "missed_oos_mean_bps": sum(missed_followups)/len(missed_followups) if missed_followups else None,
            "weak_accepted_closed_oos_n": len(weak_followups),
            "weak_accepted_oos_mean_bps": sum(weak_followups)/len(weak_followups) if weak_followups else None,
            "diagnostic_only": True, "candidate_suppression_enabled": False}


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _standard_error(values: Sequence[float]) -> float:
    if len(values) < 2:
        return float("inf")
    mean = _mean(values)
    variance = sum((x-mean)**2 for x in values)/(len(values)-1)
    return sqrt(variance/len(values))


def recommend_context_tool(outcomes: Sequence[ShadowOutcome], incumbent_tool: str,
                          minimum_n: int = 100, minimum_net_edge_bps: float = 1.0,
                          confidence_z: float = 1.96) -> dict[str, Any]:
    """Recommend a challenger only on a same-context, OOS, net-return comparison.

    Uses a conservative normal CI on the challenger-minus-incumbent mean. This is
    a research screen, not proof; serial dependence and multiple testing need
    additional robust validation before any model promotion.
    """
    for o in outcomes:
        o.validate()
    contexts = {(o.family, o.symbol, o.session, o.regime) for o in outcomes}
    if len(contexts) > 1:
        raise ValueError("Adaptive tool comparison cannot pool contexts")
    grouped: dict[str, list[float]] = {}
    for o in outcomes:
        grouped.setdefault(o.tool_id, []).append(o.net_return_bps)
    base = grouped.get(incumbent_tool, [])
    reports = {tool: {"n": len(vals), "mean_net_bps": _mean(vals)}
               for tool, vals in grouped.items()}
    eligible = []
    for tool, vals in grouped.items():
        if tool == incumbent_tool or len(vals) < minimum_n or len(base) < minimum_n:
            continue
        delta = _mean(vals) - _mean(base)
        se = sqrt(_standard_error(vals)**2 + _standard_error(base)**2)
        lower = delta - confidence_z * se
        reports[tool].update({"delta_vs_incumbent_bps": delta,
                              "confidence_lower_bound_bps": lower})
        if delta >= minimum_net_edge_bps and lower > 0:
            eligible.append((lower, delta, tool))
    eligible.sort(reverse=True)
    choice = eligible[0][2] if eligible else None
    return {"context": next(iter(contexts), None), "incumbent_tool": incumbent_tool,
            "recommended_challenger": choice, "candidate_reports": reports,
            "recommendation_status": "CHALLENGER_RESEARCH_RECOMMENDED" if choice else "KEEP_INCUMBENT_COLLECT_MORE",
            "minimum_sample": minimum_n, "no_automatic_switch": True,
            "production_promotion": False, "limitations": [
                "Use block bootstrap or dependence-robust inference before approval",
                "Correct for multiple tool comparisons",
                "Confirm on an untouched independent holdout",
                "Never adapt based on short streaks or in-sample results"]}


def build_shadow_research_report(ledger: ShadowPerformanceLedger,
                                 opportunities: Sequence[OpportunityRecord],
                                 family: str, symbol: str, session: str, regime: str) -> dict[str, Any]:
    outcomes = ledger.query(family, symbol, session, regime)
    return {"context": {"family": family, "symbol": symbol, "session": session, "regime": regime},
            "performance_by_tool": {tool: ledger.summarize(ledger.query(family, symbol, session, regime, tool))
                                    for tool in sorted({o.tool_id for o in outcomes})},
            "opportunity_audit": audit_opportunities(opportunities),
            "adaptive_recommendation": recommend_context_tool(outcomes, next(iter(sorted({o.tool_id for o in outcomes})), "")) if outcomes else None,
            "shadow_only": True, "signal_delivery_enabled": False, "trade_execution_enabled": False}
