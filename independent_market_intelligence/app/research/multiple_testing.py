"""Multiple-testing controls for large, correlated research invention pools.

Includes Benjamini-Hochberg FDR (assumption-sensitive) and Holm-Bonferroni
family-wise error control (valid under arbitrary dependence). Neither method
creates valid p-values: those must come from preregistered, suitable OOS tests.
"""
from __future__ import annotations

from typing import Sequence


def _validate(p_values: Sequence[float], alpha: float) -> None:
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between zero and one")
    if any(not isinstance(p, (int, float)) or isinstance(p, bool) or not 0 <= p <= 1
           for p in p_values):
        raise ValueError("p-values must be numeric and in [0,1]")


def benjamini_hochberg(p_values: Sequence[float], alpha: float = 0.05) -> dict[str, object]:
    """Benjamini-Hochberg FDR; dependence assumptions must be justified."""
    _validate(p_values, alpha)
    n = len(p_values)
    if n == 0:
        return {"adjusted_p_values": [], "reject": [], "alpha": alpha,
                "method": "BH_FDR", "number_of_hypotheses": 0, "research_only": True}
    order = sorted(range(n), key=lambda i: p_values[i])
    adjusted = [1.0] * n
    running = 1.0
    for rank_idx in range(n - 1, -1, -1):
        original_idx = order[rank_idx]
        running = min(running, p_values[original_idx] * n / (rank_idx + 1))
        adjusted[original_idx] = min(1.0, running)
    return {"adjusted_p_values": adjusted, "reject": [p <= alpha for p in adjusted],
            "alpha": alpha, "method": "BH_FDR", "number_of_hypotheses": n,
            "research_only": True,
            "warning": "BH assumes independence or suitable positive dependence; use Holm or justified resampling when dependence is not established"}


def holm_bonferroni(p_values: Sequence[float], alpha: float = 0.05) -> dict[str, object]:
    """Holm step-down adjusted p-values; controls FWER under arbitrary dependence."""
    _validate(p_values, alpha)
    n = len(p_values)
    if n == 0:
        return {"adjusted_p_values": [], "reject": [], "alpha": alpha,
                "method": "HOLM_BONFERRONI", "number_of_hypotheses": 0,
                "research_only": True}
    order = sorted(range(n), key=lambda i: p_values[i])
    adjusted = [1.0] * n
    running = 0.0
    for rank_idx, original_idx in enumerate(order):
        candidate = min(1.0, (n - rank_idx) * p_values[original_idx])
        running = max(running, candidate)
        adjusted[original_idx] = running
    return {"adjusted_p_values": adjusted, "reject": [p <= alpha for p in adjusted],
            "alpha": alpha, "method": "HOLM_BONFERRONI",
            "number_of_hypotheses": n, "research_only": True,
            "dependence_assumption": "No independence assumption required for FWER control"}


def invention_promotion_gate(
    p_values: Sequence[float],
    candidate_index: int,
    independent_holdout_passed: bool,
    minimum_oos_n: int,
    observed_oos_n: int,
    net_expectancy_bps: float,
    minimum_net_expectancy_bps: float,
    correction_method: str = "HOLM_BONFERRONI",
) -> dict[str, object]:
    """Fail-closed candidate gate using the complete preregistered p-value family.

    Holm is the default because candidate inventions are likely correlated.
    BH remains available only when its dependence assumptions are defensible.
    """
    if not p_values:
        raise ValueError("Full preregistered p-value vector is required")
    if not 0 <= candidate_index < len(p_values):
        raise ValueError("candidate_index outside p-value vector")
    if correction_method == "HOLM_BONFERRONI":
        adjusted = holm_bonferroni(p_values)
    elif correction_method == "BH_FDR":
        adjusted = benjamini_hochberg(p_values)
    else:
        raise ValueError("Unsupported multiple-testing correction method")
    p_adj = adjusted["adjusted_p_values"][candidate_index]
    gates = {"multiple_testing_adjusted": p_adj <= 0.05,
             "independent_holdout": independent_holdout_passed,
             "minimum_oos_sample": observed_oos_n >= minimum_oos_n,
             "positive_preregistered_net_edge": net_expectancy_bps > minimum_net_expectancy_bps}
    return {"gates": gates, "research_candidate": all(gates.values()),
            "production_promotion": False, "adjusted_p_value": p_adj,
            "correction_method": correction_method,
            "hypotheses_tested": len(p_values), "research_only": True}
