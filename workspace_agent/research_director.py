"""Autonomous research director for four-family, session-aware strategy discovery.

The director can rank only methods that pass every declared evidence gate.
It never edits production routing or enables execution. Failed hypotheses are
retained as evidence and can generate follow-up research questions.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Iterable


FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")
REQUIRED_GATES = (
    "data_quality_pass",
    "temporal_integrity_pass",
    "out_of_sample_pass",
    "walk_forward_pass",
    "multiple_testing_pass",
    "cross_cost_pass",
    "calibration_pass",
    "leakage_check_pass",
)


@dataclass(frozen=True)
class PromotionPolicy:
    min_trades: int = 100
    max_adjusted_p_value: float = 0.05
    min_profit_factor: float = 1.0
    min_net_expectancy: float = 0.0
    require_positive_every_fold: bool = True
    require_positive_every_cost_case: bool = True


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if isfinite(result) else None


def _matches(candidate_value: Any, requested_value: Any) -> bool:
    return candidate_value in (requested_value, "ANY", "*")


def evaluate_candidate(
    candidate: dict[str, Any],
    policy: PromotionPolicy = PromotionPolicy(),
) -> dict[str, Any]:
    """Return a transparent gate decision; missing evidence always fails closed."""
    reasons: list[str] = []
    for gate in REQUIRED_GATES:
        if candidate.get(gate) is not True:
            reasons.append(f"GATE_NOT_PASSED:{gate.upper()}")

    family = candidate.get("family")
    if family not in FAMILIES:
        reasons.append("INVALID_OR_MISSING_FAMILY")

    trades = candidate.get("trade_count")
    if not isinstance(trades, int) or isinstance(trades, bool) or trades < policy.min_trades:
        reasons.append("INSUFFICIENT_TRADE_COUNT")

    expectancy = _number(candidate.get("net_expectancy"))
    if expectancy is None or expectancy <= policy.min_net_expectancy:
        reasons.append("NON_POSITIVE_OR_MISSING_NET_EXPECTANCY")

    profit_factor = _number(candidate.get("profit_factor"))
    if profit_factor is None or profit_factor <= policy.min_profit_factor:
        reasons.append("PROFIT_FACTOR_NOT_ABOVE_THRESHOLD")

    p_value = _number(candidate.get("adjusted_p_value"))
    if p_value is None or p_value > policy.max_adjusted_p_value:
        reasons.append("MULTIPLE_TESTING_THRESHOLD_NOT_MET")

    folds = candidate.get("fold_net_expectancies")
    if not isinstance(folds, list) or not folds:
        reasons.append("MISSING_WALK_FORWARD_FOLD_RESULTS")
    elif policy.require_positive_every_fold and any(
        _number(value) is None or _number(value) <= 0 for value in folds
    ):
        reasons.append("NOT_POSITIVE_IN_EVERY_WALK_FORWARD_FOLD")

    costs = candidate.get("cost_case_net_expectancies")
    if not isinstance(costs, list) or not costs:
        reasons.append("MISSING_COST_SCENARIOS")
    elif policy.require_positive_every_cost_case and any(
        _number(value) is None or _number(value) <= 0 for value in costs
    ):
        reasons.append("NOT_POSITIVE_IN_EVERY_COST_SCENARIO")

    return {
        "candidate_id": str(candidate.get("candidate_id") or "UNNAMED"),
        "family": family,
        "eligible": not reasons,
        "lifecycle": "VALIDATED_CANDIDATE" if not reasons else "EXPERIMENTAL_OR_REJECTED",
        "reasons": reasons,
    }


def _candidate_score(candidate: dict[str, Any]) -> float:
    """Conservative ranking after gates; never used to bypass a failed gate."""
    expectancy = _number(candidate.get("net_expectancy")) or 0.0
    pf = _number(candidate.get("profit_factor")) or 0.0
    stability = _number(candidate.get("fold_stability")) or 0.0
    calibration = _number(candidate.get("calibration_score")) or 0.0
    # Bounded terms prevent one extreme metric from dominating selection.
    return (
        min(expectancy, 10.0) * 0.45
        + min(max(pf - 1.0, 0.0), 3.0) * 0.25
        + min(max(stability, 0.0), 1.0) * 0.20
        + min(max(calibration, 0.0), 1.0) * 0.10
    )


def select_methods(
    candidates: Iterable[dict[str, Any]],
    *,
    session: str | None,
    regime: str | None,
    policy: PromotionPolicy = PromotionPolicy(),
) -> dict[str, Any]:
    """Select independently per family, only among candidates passing all gates.

    Selection is a shadow recommendation. No production strategy is changed.
    Exact session/regime matches outrank ANY fallbacks.
    """
    rows = list(candidates)
    decisions = [evaluate_candidate(row, policy) for row in rows]
    selected: dict[str, Any] = {}
    for family in FAMILIES:
        eligible_rows = []
        for row, decision in zip(rows, decisions):
            if not decision["eligible"] or row.get("family") != family:
                continue
            if not _matches(row.get("session", "ANY"), session or "UNKNOWN"):
                continue
            if not _matches(row.get("regime", "ANY"), regime or "UNKNOWN"):
                continue
            eligible_rows.append(row)

        if not eligible_rows:
            selected[family] = {
                "state": "NO_VALIDATED_METHOD",
                "selected_candidate_id": None,
                "action": "KEEP_CURRENT_METHOD_OR_NO_SIGNAL",
                "live_change_allowed": False,
            }
            continue

        eligible_rows.sort(
            key=lambda row: (
                row.get("session") == session,
                row.get("regime") == regime,
                _candidate_score(row),
                str(row.get("candidate_id", "")),
            ),
            reverse=True,
        )
        winner = eligible_rows[0]
        selected[family] = {
            "state": "VALIDATED_SHADOW_CANDIDATE",
            "selected_candidate_id": str(winner.get("candidate_id")),
            "score": round(_candidate_score(winner), 6),
            "action": "AUTOMATICALLY_SELECT_FOR_WORKSPACE_SHADOW_CANARY",
            "automatic_shadow_selection": True,
            "human_approval_required": False,
            "scope": "ISOLATED_WORKSPACE_RESEARCH_ONLY",
            "live_change_allowed": False,
        }

    return {
        "schema_version": "1.0",
        "research_only": True,
        "execution_enabled": False,
        "session": session or "UNKNOWN",
        "regime": regime or "UNKNOWN",
        "family_decisions": selected,
        "candidate_audits": decisions,
        "policy": {
            "min_trades": policy.min_trades,
            "max_adjusted_p_value": policy.max_adjusted_p_value,
            "min_profit_factor_exclusive": policy.min_profit_factor,
            "min_net_expectancy_exclusive": policy.min_net_expectancy,
            "all_folds_positive": policy.require_positive_every_fold,
            "all_cost_cases_positive": policy.require_positive_every_cost_case,
        },
    }


def generate_research_hypotheses(context: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn observed weaknesses into testable questions, not asserted discoveries."""
    hypotheses: list[dict[str, Any]] = []
    session = str(context.get("session") or "UNSPECIFIED")
    regime = str(context.get("regime") or "UNKNOWN")
    family = context.get("family")
    if family not in FAMILIES:
        family = "ALL_FAMILIES"

    if context.get("feed_gaps"):
        hypotheses.append({
            "hypothesis_id": "HYP_FEED_COVERAGE",
            "family": family,
            "session": session,
            "regime": regime,
            "question": "Does adding verified missing market context improve out-of-sample decisions?",
            "required_work": ["source_validation", "timestamp_alignment", "ablation_test"],
            "status": "PROPOSED_NOT_TESTED",
        })
    if context.get("regime_instability"):
        hypotheses.append({
            "hypothesis_id": "HYP_REGIME_CONDITIONAL_METHOD",
            "family": family,
            "session": session,
            "regime": regime,
            "question": "Does a regime-conditional method outperform the current family baseline?",
            "required_work": ["regime_label_audit", "walk_forward", "multiple_testing_correction"],
            "status": "PROPOSED_NOT_TESTED",
        })
    if context.get("frequency_shortfall"):
        hypotheses.append({
            "hypothesis_id": "HYP_QUALITY_FREQUENCY_FRONTIER",
            "family": family,
            "session": session,
            "regime": regime,
            "question": "Can additional independent features improve candidate coverage without reducing net expectancy?",
            "required_work": ["candidate_generation", "precision_recall_frontier", "cross_cost_validation"],
            "status": "PROPOSED_NOT_TESTED",
        })
    if context.get("repeated_failures"):
        hypotheses.append({
            "hypothesis_id": "HYP_FAILURE_MODE_REPAIR",
            "family": family,
            "session": session,
            "regime": regime,
            "question": "Which measurable failure mode explains the repeated losses, and can a targeted repair survive OOS testing?",
            "required_work": ["failure_taxonomy", "counterfactual_analysis", "locked_holdout"],
            "status": "PROPOSED_NOT_TESTED",
        })
    return hypotheses
