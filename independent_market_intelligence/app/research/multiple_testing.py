"""Multiple-testing controls for large research invention pools.

Implements Benjamini-Hochberg FDR adjustment over supplied valid p-values.
P-values must come from a suitable preregistered OOS test; this module does not
manufacture significance or account for dependence by itself.
"""
from __future__ import annotations
from typing import Sequence


def benjamini_hochberg(p_values: Sequence[float], alpha: float = 0.05) -> dict[str, object]:
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between zero and one")
    if any(not 0 <= p <= 1 for p in p_values):
        raise ValueError("p-values must be in [0,1]")
    n = len(p_values)
    if n == 0:
        return {"adjusted_p_values": [], "reject": [], "alpha": alpha, "method": "BH_FDR"}
    order = sorted(range(n), key=lambda i: p_values[i])
    adjusted = [1.0] * n
    running = 1.0
    for rank_idx in range(n - 1, -1, -1):
        original_idx = order[rank_idx]
        rank = rank_idx + 1
        running = min(running, p_values[original_idx] * n / rank)
        adjusted[original_idx] = min(1.0, running)
    return {"adjusted_p_values": adjusted, "reject": [p <= alpha for p in adjusted],
            "alpha": alpha, "method": "BH_FDR", "number_of_hypotheses": n,
            "research_only": True,
            "warning": "BH assumes independence or suitable positive dependence; use stronger correction or resampling when dependence is not justified"}


def invention_promotion_gate(p_values: Sequence[float], candidate_index: int,
                             independent_holdout_passed: bool,
                             minimum_oos_n: int, observed_oos_n: int,
                             net_expectancy_bps: float,
                             minimum_net_expectancy_bps: float) -> dict[str, object]:
    """Gate one invention using the complete preregistered p-value family.

    Supplying a single p-value plus a guessed hypothesis count is deliberately
    unsupported: BH needs the actual p-values for the tested family.
    """
    if not p_values:
        raise ValueError("Full preregistered p-value vector is required")
    if not 0 <= candidate_index < len(p_values):
        raise ValueError("candidate_index outside p-value vector")
    adjusted = benjamini_hochberg(p_values)
    p_adj = adjusted["adjusted_p_values"][candidate_index]
    gates = {"multiple_testing_adjusted": p_adj <= 0.05,
             "independent_holdout": independent_holdout_passed,
             "minimum_oos_sample": observed_oos_n >= minimum_oos_n,
             "positive_preregistered_net_edge": net_expectancy_bps > minimum_net_expectancy_bps}
    return {"gates": gates, "research_candidate": all(gates.values()),
            "production_promotion": False, "adjusted_p_value": p_adj,
            "hypotheses_tested": len(p_values), "research_only": True}
