"""Steps 86-90: conservative out-of-sample strategy validation gate.

Research-only. This module evaluates already-computed, chronologically ordered
fold returns and cost-stress scenarios. It never approves live signals or orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable
import math
import statistics


@dataclass(frozen=True)
class GatePolicy:
    min_total_trades: int = 100
    min_folds: int = 6
    min_positive_folds: int = 5
    min_profit_factor: float = 1.20
    max_drawdown_pips: float = 150.0
    required_cost_scenario_pips: float = 1.0


def _valid_returns(values: Iterable[float]) -> list[float]:
    out = [float(v) for v in values]
    if any(not math.isfinite(v) for v in out):
        raise ValueError("returns must be finite")
    return out


def summarize_returns(values: Iterable[float]) -> dict[str, Any]:
    rows = _valid_returns(values)
    if not rows:
        return {"n": 0, "net_pips": 0.0, "mean_pips": None,
                "median_pips": None, "profit_factor": None,
                "max_drawdown_pips": 0.0, "positive_trades": 0}
    wins = sum(x for x in rows if x > 0)
    losses = -sum(x for x in rows if x < 0)
    curve = peak = max_dd = 0.0
    for value in rows:
        curve += value
        peak = max(peak, curve)
        max_dd = max(max_dd, peak - curve)
    pf = wins / losses if losses > 0 else (math.inf if wins > 0 else None)
    return {"n": len(rows), "net_pips": round(sum(rows), 6),
            "mean_pips": round(statistics.mean(rows), 6),
            "median_pips": round(statistics.median(rows), 6),
            "profit_factor": pf, "max_drawdown_pips": round(max_dd, 6),
            "positive_trades": sum(x > 0 for x in rows)}


def evaluate_research_gate(*, fold_returns: list[list[float]],
                           cost_scenarios: dict[float, list[float]],
                           policy: GatePolicy | None = None) -> dict[str, Any]:
    """Return RESEARCH_HOLD or RESEARCH_PASS; never live approval.

    Fold returns must be chronological, disjoint OOS folds. The required cost
    scenario must be present. Cost scenarios must preserve trade count/order.
    """
    p = policy or GatePolicy()
    if not isinstance(fold_returns, list) or not isinstance(cost_scenarios, dict):
        raise ValueError("fold_returns and cost_scenarios have invalid types")
    folds = [_valid_returns(x) for x in fold_returns]
    if any(not x for x in folds):
        raise ValueError("empty OOS fold is not accepted")
    if len(folds) < p.min_folds:
        return _hold("INSUFFICIENT_OOS_FOLDS", folds=len(folds))
    flat = [v for fold in folds for v in fold]
    base = summarize_returns(flat)
    fold_stats = [summarize_returns(x) for x in folds]
    positive_folds = sum(x["net_pips"] > 0 for x in fold_stats)
    required_cost = float(p.required_cost_scenario_pips)
    if required_cost not in cost_scenarios:
        return _hold("REQUIRED_COST_STRESS_SCENARIO_MISSING", base=base,
                     positive_folds=positive_folds)
    stressed = _valid_returns(cost_scenarios[required_cost])
    if len(stressed) != len(flat):
        raise ValueError("cost stress scenario must match OOS trade count")
    stress_stats = summarize_returns(stressed)

    reasons = []
    if base["n"] < p.min_total_trades:
        reasons.append("INSUFFICIENT_TRADE_COUNT")
    if positive_folds < p.min_positive_folds:
        reasons.append("INSUFFICIENT_POSITIVE_FOLDS")
    if base["profit_factor"] is None or base["profit_factor"] < p.min_profit_factor:
        reasons.append("BASE_PROFIT_FACTOR_BELOW_THRESHOLD")
    if base["max_drawdown_pips"] > p.max_drawdown_pips:
        reasons.append("BASE_DRAWDOWN_ABOVE_THRESHOLD")
    if stress_stats["net_pips"] <= 0 or stress_stats["profit_factor"] is None or stress_stats["profit_factor"] < 1.0:
        reasons.append("COST_STRESS_NOT_PROFITABLE")

    status = "RESEARCH_PASS" if not reasons else "RESEARCH_HOLD"
    return {"status": status, "reasons": reasons,
            "base_metrics": base, "cost_stress_pips": required_cost,
            "cost_stress_metrics": stress_stats,
            "fold_metrics": fold_stats, "positive_folds": positive_folds,
            "approved_for_live": False, "signal_eligible": False,
            "execution_enabled": False,
            "warning": "پاسخ این دروازه فقط پژوهشی است و مجوز سیگنال یا معامله زنده نیست."}


def _hold(reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": "RESEARCH_HOLD", "reasons": [reason],
            "approved_for_live": False, "signal_eligible": False,
            "execution_enabled": False, **extra}
