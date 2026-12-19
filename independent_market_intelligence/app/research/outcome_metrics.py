"""Compute performance metrics from itemized closed outcomes and opportunity coverage."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from typing import Any, Mapping

from .cost_reconciliation import reconcile_costed_pairs


def _utc(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("OPPORTUNITY_TIMESTAMP_MISSING")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("OPPORTUNITY_TIMESTAMP_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("OPPORTUNITY_TIMESTAMP_TIMEZONE_REQUIRED")
    return parsed.astimezone(timezone.utc).isoformat()


def compute_outcome_metrics(costed_pairs: Any, opportunity_ledger: Any,
                            expected_scope: Mapping[str, str]) -> dict[str, Any]:
    """Derive expectancy, PF, win rate, drawdown and coverage without caller metrics."""
    paired, cost_audit = reconcile_costed_pairs(costed_pairs)
    paired = tuple(sorted(paired, key=lambda row: _utc(row.timestamp)))
    if not isinstance(opportunity_ledger, list) or not opportunity_ledger:
        raise ValueError("OPPORTUNITY_LEDGER_MISSING")
    candidate_trade_times: dict[str, str] = {}
    for pair in costed_pairs:
        leg = pair.get("candidate")
        if not isinstance(leg, Mapping):
            raise ValueError("CANDIDATE_TRADE_LEDGER_INVALID")
        trade_id = str(leg.get("trade_id", "")).strip()
        if not trade_id or trade_id in candidate_trade_times:
            raise ValueError("CANDIDATE_TRADE_ID_MISSING_OR_DUPLICATED")
        candidate_trade_times[trade_id] = _utc(leg.get("timestamp"))
    opportunity_ids: set[str] = set()
    accepted_trade_ids: set[str] = set()
    eligible_count = 0
    for row in opportunity_ledger:
        if not isinstance(row, Mapping):
            raise ValueError("OPPORTUNITY_ROW_INVALID")
        opportunity_id = str(row.get("opportunity_id", "")).strip()
        if not opportunity_id or opportunity_id in opportunity_ids:
            raise ValueError("OPPORTUNITY_ID_MISSING_OR_DUPLICATED")
        opportunity_ids.add(opportunity_id)
        timestamp = _utc(row.get("timestamp"))
        if row.get("eligible") not in (True, False) or row.get("accepted") not in (True, False):
            raise ValueError("OPPORTUNITY_ELIGIBILITY_OR_ACCEPTANCE_INVALID")
        if (not isinstance(row.get("source_ids"), (list, tuple))
                or not row["source_ids"]
                or any(not str(x).strip() for x in row["source_ids"])):
            raise ValueError("OPPORTUNITY_SOURCE_PROVENANCE_MISSING")
        for key in ("family", "symbol", "session", "regime"):
            if row.get(key) != expected_scope.get(key):
                raise ValueError(f"OPPORTUNITY_SCOPE_MISMATCH:{key}")
        eligible = row["eligible"] is True
        accepted = row["accepted"] is True
        if eligible:
            eligible_count += 1
        trade_id = str(row.get("candidate_trade_id", "")).strip()
        if accepted and not eligible:
            raise ValueError("INELIGIBLE_OPPORTUNITY_ACCEPTED")
        if accepted:
            if not trade_id or trade_id not in candidate_trade_times:
                raise ValueError("ACCEPTED_OPPORTUNITY_TRADE_NOT_IN_COST_LEDGER")
            if trade_id in accepted_trade_ids:
                raise ValueError("CANDIDATE_TRADE_LINKED_TO_MULTIPLE_OPPORTUNITIES")
            if candidate_trade_times[trade_id] != timestamp:
                raise ValueError("OPPORTUNITY_TRADE_TIMESTAMP_MISMATCH")
            accepted_trade_ids.add(trade_id)
        elif trade_id:
            raise ValueError("REJECTED_OPPORTUNITY_HAS_CANDIDATE_TRADE")
    if eligible_count < 1:
        raise ValueError("NO_ELIGIBLE_OPPORTUNITIES")
    if accepted_trade_ids != set(candidate_trade_times):
        raise ValueError("OPPORTUNITY_LEDGER_DOES_NOT_COVER_ALL_CANDIDATE_TRADES")
    if len(accepted_trade_ids) > eligible_count:
        raise ValueError("ACCEPTED_SIGNALS_EXCEED_ELIGIBLE_OPPORTUNITIES")

    returns = [row.candidate_net_bps for row in paired]
    if not returns:
        raise ValueError("CLOSED_CANDIDATE_OUTCOMES_MISSING")
    if any(not isfinite(value) or value <= -10000 for value in returns):
        raise ValueError("CANDIDATE_RETURN_OUT_OF_EQUITY_RANGE")
    wins = [value for value in returns if value > 0]
    losses = [value for value in returns if value < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor_defined = gross_loss > 0
    profit_factor = gross_profit / gross_loss if profit_factor_defined else 0.0
    equity = peak = 1.0
    max_drawdown = 0.0
    for row in paired:
        equity *= 1.0 + row.candidate_net_bps / 10000.0
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)
    return {
        "sample_size": len(returns),
        "net_expectancy_bps": sum(returns) / len(returns),
        "profit_factor": profit_factor,
        "profit_factor_defined": profit_factor_defined,
        "win_rate": len(wins) / len(returns),
        "coverage": len(accepted_trade_ids) / eligible_count,
        "drawdown": max_drawdown,
        "eligible_opportunities": eligible_count,
        "accepted_signals": len(accepted_trade_ids),
        "cost_ledger_sha256": cost_audit["ledger_sha256"],
        "metrics_source": "RECOMPUTED_CLOSED_COSTED_OUTCOME_AND_OPPORTUNITY_LEDGER",
        "research_only": True,
    }
