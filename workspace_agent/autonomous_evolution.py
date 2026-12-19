"""Autonomous evidence-led research evolution for the four Workspace families.

Generates and prioritizes research tasks/tools without user approval. It may select
validated candidates for isolated Shadow testing, but never changes production routing
or enables execution. Missing evidence always yields no validated method.
"""
from __future__ import annotations

from typing import Any

from .research_director import FAMILIES, PromotionPolicy, select_methods

_RESEARCH_TOOL_BLUEPRINTS = {
    "SCALP": {
        "tool_id": "SCALP_EVENT_CLUSTER_MOMENTUM_V1",
        "method_family": "PRICE_EVENT_CLUSTERING_PLUS_VOLATILITY_NORMALIZED_MOMENTUM",
        "hypothesis": "Event-cluster timing plus normalized impulse improves short-horizon continuation classification after spread.",
        "features": ["event_cluster_intensity_proxy", "normalized_impulse_atr", "range_expansion_ratio"],
        "baseline": ["prior_return_sign", "ATR", "absolute_return_count"],
    },
    "SWING": {
        "tool_id": "SWING_PATH_EFFICIENCY_REGIME_V1",
        "method_family": "WAVE_PERSISTENCE_AND_REGIME_CONDITIONING",
        "hypothesis": "Path efficiency and regime-conditioned wave pressure reduce false swing continuation signals.",
        "features": ["path_efficiency", "directional_pressure", "range_expansion_ratio"],
        "baseline": ["prior_return_sign", "simple momentum", "unconditional regime"],
    },
    "MULTI_DAY": {
        "tool_id": "MULTIDAY_VOLATILITY_CROSS_CONTEXT_V1",
        "method_family": "VOLATILITY_FORECAST_AND_CROSS_MARKET_CONTEXT",
        "hypothesis": "Volatility forecast and verified cross-market context improve multi-day forecast calibration after costs.",
        "features": ["EWMA volatility forecast", "GARCH family comparison", "aligned cross-market lagged returns"],
        "baseline": ["historical volatility", "single-pair trend", "no cross-market context"],
    },
    "FUTURE_TURNING_POINT": {
        "tool_id": "TURNING_POINT_WAVE_EXHAUSTION_V1",
        "method_family": "WAVE_EXHAUSTION_REJECTION_AND_EVENT_CLUSTERING",
        "hypothesis": "Wave weakening, rejection anatomy and clustered price events increase future reversal-event precision versus matched baseline.",
        "features": ["wave_exhaustion_proxy", "upper_rejection_ratio", "lower_rejection_ratio", "event_cluster_intensity_proxy"],
        "baseline": ["RSI/ROC reversal", "opposing candle", "unconditional reversal rate"],
    },
}

_REQUIRED_RESEARCH_GATES = [
    "source_and_data_quality_review",
    "closed_bar_temporal_integrity",
    "feature_ablation_against_baseline",
    "chronological_walk_forward",
    "untouched_holdout",
    "multiple_testing_correction",
    "spread_commission_slippage_swap",
    "calibration_and_uncertainty",
    "minimum_sample_and_regime_coverage",
]


def build_autonomous_evolution_plan(
    daily_audit: dict[str, Any],
    *,
    validated_candidates: list[dict[str, Any]] | None = None,
    session: str | None = None,
    regime: str | None = None,
) -> dict[str, Any]:
    """Automatically propose per-family research repairs and select only gated Shadow methods."""
    family_reports = daily_audit.get("family_reports") if isinstance(daily_audit, dict) else {}
    family_reports = family_reports if isinstance(family_reports, dict) else {}
    experiments = []
    diagnostics = {}
    for family in FAMILIES:
        report = family_reports.get(family) or {}
        signals = int(report.get("signals_created") or 0)
        resolved = int(report.get("resolved_proxy_count") or 0)
        ambiguous = int(report.get("ambiguous_count") or 0)
        pending = int(report.get("unverified_or_pending_count") or 0)
        target_rate = report.get("proxy_target_rate")
        if signals == 0:
            weakness = "NO_DAILY_SAMPLE"
            priority = "DATA_COVERAGE"
            action = "ACQUIRE_OR_VERIFY_FAMILY_OUTCOME_DATA"
        elif resolved < 20:
            weakness = "LOW_RESOLVED_SAMPLE"
            priority = "SAMPLE_ADEQUACY"
            action = "EXTEND_HISTORY_AND_REPORT_UNCERTAINTY"
        elif ambiguous > 0:
            weakness = "AMBIGUOUS_INTRABAR_PATHS"
            priority = "OUTCOME_LABEL_QUALITY"
            action = "TEST_INTRABAR_ORDER_RESOLUTION_AND_TICK_PATH"
        elif pending / max(signals, 1) >= 0.25:
            weakness = "OUTCOME_COVERAGE_GAP"
            priority = "DATA_QUALITY"
            action = "REPAIR_TIMESTAMP_AND_CLOSED_BAR_COVERAGE"
        elif isinstance(target_rate, (int, float)) and target_rate < 0.45:
            weakness = "LOW_PROXY_TARGET_RATE"
            priority = "FAILURE_MODE_RESEARCH"
            action = "GENERATE_REGIME_AND_ENTRY_FAILURE_ABLATIONS"
        else:
            weakness = "NO_CONFIRMED_WEAKNESS_OR_INSUFFICIENT_EVIDENCE"
            priority = "CONTINUE_MONITORING"
            action = "RETEST_STRENGTH_AND_CHECK_COST_AND_CALIBRATION"
        blueprint = dict(_RESEARCH_TOOL_BLUEPRINTS[family])
        experiments.append({
            "family": family,
            "experiment_id": blueprint["tool_id"],
            "method_family": blueprint["method_family"],
            "hypothesis": blueprint["hypothesis"],
            "features_or_model_inputs": blueprint["features"],
            "baseline": blueprint["baseline"],
            "daily_audit_weakness": weakness,
            "priority": priority,
            "next_action": action,
            "sample_context": {"signals_created": signals, "resolved_proxy_count": resolved,
                               "ambiguous_count": ambiguous, "unverified_count": pending,
                               "proxy_target_rate": target_rate},
            "required_gates": list(_REQUIRED_RESEARCH_GATES),
            "status": "AUTO_GENERATED_RESEARCH_PROPOSAL_NOT_TESTED",
            "human_approval_required_for_research_generation": False,
            "family_isolation": True,
        })
        diagnostics[family] = {
            "strength_status": "UNCONFIRMED_UNTIL_REPEATED_OOS_AND_NET_COST_EVIDENCE",
            "weakness": weakness,
            "priority": priority,
            "automatic_research_action": action,
            "operational_method_changed": False,
        }
    selection = select_methods(
        validated_candidates or [],
        session=session,
        regime=regime,
        policy=PromotionPolicy(),
    )
    return {
        "schema_version": "1.0",
        "engine_id": "AUTONOMOUS_RESEARCH_EVOLUTION_DIRECTOR",
        "families": list(FAMILIES),
        "daily_audit_day": daily_audit.get("audit_day"),
        "family_diagnostics": diagnostics,
        "generated_experiments": experiments,
        "generated_experiment_count": len(experiments),
        "validated_candidate_registry_count": len(validated_candidates or []),
        "candidate_registry_state": "EVIDENCE_GATED_INPUT_ONLY",
        "shadow_method_selection": selection,
        "autonomous_research_generation_enabled": True,
        "automatic_shadow_selection_enabled": True,
        "human_approval_required_for_research_generation": False,
        "human_approval_required_for_shadow_selection": False,
        "live_strategy_change_allowed": False,
        "production_routing_change_allowed": False,
        "execution_enabled": False,
        "evidence_state": "RESEARCH_ONLY",
    }
