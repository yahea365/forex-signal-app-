import hashlib
import json
from datetime import datetime, timedelta

from app.research.invention_cycle import (
    Component, InventionComposer, InventionEvaluator, InventionStatus,
    MarketBehaviorGapDetector, NeedType, PerformanceGapDetector,
    ResearchContext, ScientificGapDetector, run_invention_cycle, _audit_gate_evidence,
)


def costed_pairs(net_rows, prefix):
    result = []
    for index, row in enumerate(net_rows):
        timestamp = row["timestamp"]
        def leg(side, net):
            return {
                "trade_id": f"{prefix}-{side}-{index}",
                "timestamp": timestamp,
                "gross_return_bps": float(net) + 2.0,
                "spread_cost_bps": 1.0,
                "commission_cost_bps": 0.5,
                "slippage_cost_bps": 0.5,
                "financing_cost_bps": 0.0,
                "cost_model_id": "test-broker-cost-model",
                "cost_model_version": "v1",
                "source_ids": ["test-fill-ledger", "test-broker-cost-schedule"],
                "closed": True,
            }
        result.append({
            "pair_id": f"{prefix}-pair-{index}", "timestamp": timestamp,
            "candidate": leg("candidate", row["candidate_net_bps"]),
            "baseline": leg("baseline", row["baseline_net_bps"]),
        })
    return result


def opportunity_ledger(costed, prefix, eligible_extra=150):
    rows = []
    for pair in costed:
        rows.append({
            "opportunity_id": pair["pair_id"], "timestamp": pair["timestamp"],
            "eligible": True, "accepted": True,
            "candidate_trade_id": pair["candidate"]["trade_id"],
            "source_ids": ["eligible-opportunity-ledger"],
            "family": "SCALP", "symbol": "EURUSD",
            "session": "LONDON", "regime": "TRENDING",
        })
    last = max(datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
               for row in rows)
    for index in range(eligible_extra):
        timestamp = (last + timedelta(seconds=index + 1)).isoformat()
        rows.append({
            "opportunity_id": f"{prefix}-unaccepted-{index}",
            "timestamp": timestamp, "eligible": True, "accepted": False,
            "candidate_trade_id": "",
            "source_ids": ["eligible-opportunity-ledger"],
            "family": "SCALP", "symbol": "EURUSD",
            "session": "LONDON", "regime": "TRENDING",
        })
    return rows


def gate_evidence(invention):
    result = {}
    for gate in InventionEvaluator.REQUIRED_GATES:
        artifact = {"gate": gate, "result": "PASS", "fixture": "auditable-test-evidence-v1"}
        digest = hashlib.sha256(json.dumps(
            artifact, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()).hexdigest()
        result[gate] = {
            "passed": True, "artifact_id": f"test-artifact:{gate}",
            "artifact": artifact, "artifact_sha256": digest,
            "evaluator_id": "test-evaluator-v1",
            "evaluated_at": "2026-01-01T00:00:00Z",
            "invention_id": invention.invention_id,
            "preregistration_id": invention.preregistration_id,
        }
    return result


def context(family="SCALP", snapshot="snap-001"):
    return ResearchContext(family, "EURUSD", "LONDON", "TRENDING", snapshot)


def evidence():
    return {
        "evidence_ids": ["ev-1"],
        "provenance": {"source": "test-feed", "as_of": "2026-01-01T10:00:00Z"},
        "unresolved_scientific_gaps": [{"description": "Unmodeled nonlinear interaction",
                                        "severity": .8, "target": "improve calibrated probability"}],
        "oos_closed_net_performance": {"is_oos": True, "n": 200,
                                       "net_expectancy_bps": -3.0},
        "unmodeled_market_behaviors": [{"description": "Volatility burst not represented",
                                        "severity": .7, "target": "detect burst regimes"}],
        "minimum_sample": 50,
        "net_expectancy_floor_bps": 0,
    }


def components():
    return [
        Component("atr", "indicator", "1", "ATR measures realized volatility",
                  "ohlc", "volatility"),
        Component("entropy", "science", "1", "Entropy measures uncertainty",
                  "returns", "uncertainty"),
        Component("hmm", "model", "1", "HMM estimates latent regime",
                  "features", "regime_probability"),
        Component("wavelet", "statistical_method", "1", "Wavelet separates scales",
                  "prices", "scale_features"),
    ]


def test_three_need_detectors_are_independent_and_emit_evidence_backed_needs():
    c, e = context(), evidence()
    assert len(ScientificGapDetector().detect(c, e)) == 1
    assert len(PerformanceGapDetector().detect(c, e)) == 1
    assert len(MarketBehaviorGapDetector().detect(c, e)) == 1
    assert {n.need_type for n in [
        ScientificGapDetector().detect(c, e)[0],
        PerformanceGapDetector().detect(c, e)[0],
        MarketBehaviorGapDetector().detect(c, e)[0],
    ]} == set(NeedType)


def test_performance_detector_ignores_non_oos_and_small_sample():
    e = evidence()
    e["oos_closed_net_performance"]["is_oos"] = False
    assert PerformanceGapDetector().detect(context(), e) == []
    e["oos_closed_net_performance"]["is_oos"] = True
    e["oos_closed_net_performance"]["n"] = 2
    assert PerformanceGapDetector().detect(context(), e) == []


def test_composer_creates_multi_discipline_candidates_and_requires_preregistration():
    needs = ScientificGapDetector().detect(context(), evidence())
    candidates = InventionComposer().compose(needs, components(), "baseline-v1", "prereg-1")
    assert candidates
    assert all(len(i.components) >= 2 for i in candidates)
    assert all(len({c.kind for c in i.components}) >= 2 for i in candidates)
    assert all(i.research_only for i in candidates)
    try:
        InventionComposer().compose(needs, components(), "", "prereg-1")
    except ValueError:
        pass
    else:
        raise AssertionError("missing baseline must be rejected")


def test_context_isolation_prevents_cross_family_invention_mix():
    needs = ScientificGapDetector().detect(context("SCALP"), evidence())
    needs += ScientificGapDetector().detect(context("SWING"), evidence())
    try:
        InventionComposer().compose(needs, components(), "base", "pre")
    except ValueError as exc:
        assert "Cannot mix" in str(exc)
    else:
        raise AssertionError("mixed family contexts must not be composed")


def test_evaluator_requires_all_scientific_and_oos_gates_and_never_promotes():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    passed = {g: True for g in InventionEvaluator.REQUIRED_GATES}
    result = InventionEvaluator().evaluate(inv, {
        "gates": passed, "gate_evidence": gate_evidence(inv),
        "evaluation_scope": {"family": "SCALP", "symbol": "EURUSD",
                            "session": "LONDON", "regime": "TRENDING",
                            "baseline_id": "base", "preregistration_id": "pre"},
        "sample_size": 150, "closed_outcomes_only": True,
        "preregistered": True, "net_of_all_costs": True,
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "multiple_testing_adjusted": True,
        "preregistered_p_values": [1 / 1201, 0.12, 0.24, 0.55],
        "candidate_hypothesis_index": 0, "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_costed_pairs": costed_pairs([
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)], "holdout"),
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "baseline_costed_pairs": costed_pairs([
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)], "baseline"),
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 7},
        "opportunity_ledger": opportunity_ledger(costed_pairs([
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)], "baseline"), "baseline"),
        "holdout_opportunity_ledger": opportunity_ledger(costed_pairs([
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)], "holdout"), "holdout"),
        "metrics": {"net_expectancy_bps": 4.0},
    })
    assert result.status == InventionStatus.VALIDATION_CANDIDATE
    assert result.production_promotion is False
    assert result.research_only is True


def test_evaluator_rejects_leakage_and_missing_holdout():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    result = InventionEvaluator().evaluate(inv, {
        "gates": {}, "sample_size": 5, "closed_outcomes_only": False,
        "preregistered": False, "net_of_all_costs": False,
        "multiple_testing_adjusted": False, "independent_holdout": False,
        "metrics": {},
    })
    assert result.status in (InventionStatus.REJECTED, InventionStatus.NEEDS_MORE_DATA)
    assert "GATE_FAILED:information_leakage" in result.reason_codes
    assert "TEMPORAL_MANIFEST_MISSING" in result.reason_codes
    assert "INDEPENDENT_HOLDOUT_INVALID:HOLDOUT_PAIRED_EVIDENCE_MISSING" in result.reason_codes
    assert result.production_promotion is False


def test_full_cycle_reports_shadow_only_and_no_trading():
    result = run_invention_cycle(context(), evidence(), components(), "base", "pre")
    assert len(result["detector_ids"]) == 3
    assert result["needs_count"] >= 3
    assert result["candidate_inventions_count"] > 0
    assert result["status"] == "SHADOW_RESEARCH_ONLY"
    assert result["production_promotion_enabled"] is False
    assert result["signal_delivery_enabled"] is False
    assert result["trade_execution_enabled"] is False


def test_need_and_invention_ids_distinguish_separate_evidence_gaps():
    c = context()
    e = evidence()
    e["unresolved_scientific_gaps"].append({
        "description": "Unmodeled volatility interaction",
        "severity": .6,
        "target": "improve calibrated probability",
    })
    needs = ScientificGapDetector().detect(c, e)
    assert len(needs) == 2
    assert len({need.need_id for need in needs}) == 2
    first = InventionComposer().compose([needs[0]], components(), "base", "pre")
    second = InventionComposer().compose([needs[1]], components(), "base", "pre")
    assert {item.invention_id for item in first}.isdisjoint(
        {item.invention_id for item in second}
    )


def test_evaluator_fails_closed_on_non_finite_or_out_of_range_metrics():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    result = InventionEvaluator().evaluate(inv, {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "gate_evidence": gate_evidence(inv),
        "sample_size": 150,
        "closed_outcomes_only": True,
        "preregistered": True,
        "net_of_all_costs": True,
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "multiple_testing_adjusted": True,
        "preregistered_p_values": [1 / 1201, 0.12, 0.24, 0.55],
        "candidate_hypothesis_index": 0,
        "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "metrics": {"net_expectancy_bps": float("nan"), "profit_factor": 1.2,
                    "win_rate": 1.4, "coverage": .4, "drawdown": .1},
    })
    assert result.status == InventionStatus.REJECTED
    assert "NON_FINITE_METRIC_VALUE" in result.reason_codes
    assert "METRIC_OUT_OF_RANGE" in result.reason_codes
    assert result.production_promotion is False


def test_evaluator_requires_computed_paired_baseline_not_a_boolean_claim():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "sample_size": 150, "closed_outcomes_only": True, "preregistered": True,
        "net_of_all_costs": True, "multiple_testing_adjusted": True,
        "preregistered_p_values": [1 / 1201, 0.12, 0.24, 0.55],
        "candidate_hypothesis_index": 0,
        "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "metrics": {"net_expectancy_bps": 2, "profit_factor": 1.2,
                    "win_rate": .58, "coverage": .4, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.status == InventionStatus.REJECTED
    assert "BASELINE_COMPARISON_INVALID:PAIRED_BASELINE_EVIDENCE_MISSING" in result.reason_codes
    assert result.gates["baseline_comparison"] is False


def test_evaluator_rejects_candidate_without_positive_bootstrap_baseline_edge():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "sample_size": 150, "closed_outcomes_only": True, "preregistered": True,
        "net_of_all_costs": True, "multiple_testing_adjusted": True,
        "preregistered_p_values": [1 / 1201, 0.12, 0.24, 0.55],
        "candidate_hypothesis_index": 0,
        "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 1.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 2.0}
            for i in range(150)
        ],
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "metrics": {"net_expectancy_bps": 2, "profit_factor": 1.2,
                    "win_rate": .58, "coverage": .4, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.status == InventionStatus.REJECTED
    assert "BASELINE_NET_EDGE_NOT_CONFIRMED" in result.reason_codes
    assert result.gates["baseline_comparison"] is False


def test_evaluator_requires_complete_preregistered_pvalue_family():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "sample_size": 150, "closed_outcomes_only": True, "preregistered": True,
        "net_of_all_costs": True, "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "metrics": {"net_expectancy_bps": 2, "profit_factor": 1.2,
                    "win_rate": .58, "coverage": .4, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.status == InventionStatus.REJECTED
    assert any(reason.startswith("MULTIPLE_TESTING_EVIDENCE_INVALID:") for reason in result.reason_codes)


def test_evaluator_rejects_candidate_after_holm_familywise_correction():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "sample_size": 150, "closed_outcomes_only": True, "preregistered": True,
        "net_of_all_costs": True, "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "preregistered_p_values": [1 / 1201] + [.01] * 100,
        "candidate_hypothesis_index": 0,
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "metrics": {"net_expectancy_bps": 2, "profit_factor": 1.2,
                    "win_rate": .58, "coverage": .4, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.status == InventionStatus.REJECTED
    assert "MULTIPLE_TESTING_NOT_SIGNIFICANT_AFTER_HOLM" in result.reason_codes


def test_evaluator_rejects_candidate_pvalue_not_matching_paired_edge_test():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "sample_size": 150, "closed_outcomes_only": True, "preregistered": True,
        "net_of_all_costs": True, "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "preregistered_p_values": [.02, .12, .24],
        "candidate_hypothesis_index": 0,
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (0.5 if i % 2 else -0.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "metrics": {"net_expectancy_bps": 2, "profit_factor": 1.2,
                    "win_rate": .58, "coverage": .4, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.status == InventionStatus.REJECTED
    assert any("CANDIDATE_P_VALUE_DOES_NOT_MATCH_PAIRED_BASELINE_TEST" in reason
               for reason in result.reason_codes)


def test_evaluator_rejects_declared_oos_metrics_that_disagree_with_paired_returns():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "sample_size": 150, "closed_outcomes_only": True, "preregistered": True,
        "net_of_all_costs": True, "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "preregistered_p_values": [1 / 1201, .12, .24],
        "candidate_hypothesis_index": 0,
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (.5 if i % 2 else -.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (.5 if i % 2 else -.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "holdout_preregistered_before_opening": True,
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "metrics": {"net_expectancy_bps": 2.0, "profit_factor": 1.2,
                    "win_rate": .58, "coverage": .4, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.status == InventionStatus.REJECTED
    assert "NET_EXPECTANCY_DOES_NOT_MATCH_PAIRED_OUTCOMES" in result.reason_codes


def test_evaluator_rejects_declared_oos_sample_size_that_disagrees_with_paired_returns():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES},
        "sample_size": 149, "closed_outcomes_only": True, "preregistered": True,
        "net_of_all_costs": True, "independent_holdout": True,
        "holdout_preregistered_before_opening": True,
        "preregistered_p_values": [1 / 1201, .12, .24],
        "candidate_hypothesis_index": 0,
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (.5 if i % 2 else -.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0 + (.5 if i % 2 else -.5), "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "holdout_preregistered_before_opening": True,
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars-1", "source_id": "market-feed-v1",
                         "observed_at": "2026-12-19T09:59:00Z"}],
        },
        "metrics": {"net_expectancy_bps": 4.0, "profit_factor": 1.2,
                    "win_rate": .58, "coverage": .4, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.status == InventionStatus.REJECTED
    assert "OOS_SAMPLE_SIZE_DOES_NOT_MATCH_PAIRED_OUTCOMES" in result.reason_codes


def test_scientific_gate_artifacts_are_hash_and_scope_verified():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    valid = gate_evidence(inv)
    gates, reasons = _audit_gate_evidence({"gate_evidence": valid}, inv)
    assert all(gates.values())
    assert reasons == []

    tampered = {key: dict(value) for key, value in valid.items()}
    tampered["math"]["artifact"] = {"gate": "math", "result": "FAIL"}
    gates, reasons = _audit_gate_evidence({"gate_evidence": tampered}, inv)
    assert gates["math"] is False
    assert any("ARTIFACT_HASH_MISMATCH" in reason for reason in reasons)

    wrong_scope = {key: dict(value) for key, value in valid.items()}
    wrong_scope["statistics"]["invention_id"] = "INV-OTHER"
    gates, reasons = _audit_gate_evidence({"gate_evidence": wrong_scope}, inv)
    assert gates["statistics"] is False
    assert any("GATE_INVENTION_SCOPE_MISMATCH" in reason for reason in reasons)


def test_scientific_gate_artifacts_cannot_be_replaced_by_boolean_flags():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    gates, reasons = _audit_gate_evidence({
        "gates": {gate: True for gate in InventionEvaluator.REQUIRED_GATES}
    }, inv)
    assert not any(gates.values())
    assert len([r for r in reasons if r.startswith("GATE_EVIDENCE_MISSING:")]) == len(
        InventionEvaluator.REQUIRED_GATES
    )


def test_evaluator_rejects_cross_horizon_or_baseline_scope_mismatch():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context("SCALP"), evidence()), components(), "base", "pre"
    )[0]
    result = InventionEvaluator().evaluate(inv, {
        "gate_evidence": gate_evidence(inv),
        "evaluation_scope": {"family": "SWING", "symbol": "EURUSD",
                             "session": "LONDON", "regime": "TRENDING",
                             "baseline_id": "different-baseline",
                             "preregistration_id": "pre"},
    })
    assert result.status in (InventionStatus.REJECTED, InventionStatus.NEEDS_MORE_DATA)
    assert "EVALUATION_SCOPE_MISSING_OR_MISMATCHED" in result.reason_codes
    assert result.gates["evaluation_scope"] is False



def test_evaluator_rejects_boolean_only_cost_claim_without_itemized_ledgers():
    inv = InventionComposer().compose(
        ScientificGapDetector().detect(context(), evidence()), components(), "base", "pre"
    )[0]
    supplied = {
        "gate_evidence": gate_evidence(inv),
        "evaluation_scope": {"family": "SCALP", "symbol": "EURUSD",
            "session": "LONDON", "regime": "TRENDING",
            "baseline_id": "base", "preregistration_id": "pre"},
        "sample_size": 150, "closed_outcomes_only": True,
        "preregistered": True, "net_of_all_costs": True,
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0, "baseline_net_bps": 1.0}
            for i in range(150)],
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "holdout_paired_outcomes": [
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 4.0, "baseline_net_bps": 1.0}
            for i in range(150)],
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200},
        "holdout_preregistered_before_opening": True,
        "temporal_evidence_manifest": {
            "snapshot_time": "2026-12-19T10:00:00Z",
            "records": [{"evidence_id": "bars", "source_id": "feed",
                         "observed_at": "2026-12-19T09:59:00Z"}]},
        "metrics": {"net_expectancy_bps": 4, "profit_factor": 1.2,
                    "win_rate": .6, "coverage": .5, "drawdown": .1},
    }
    result = InventionEvaluator().evaluate(inv, supplied)
    assert result.gates["economic_net_costs"] is False
    assert "BASELINE_ITEMIZED_COST_RECONCILIATION_FAILED" in result.reason_codes
    assert "HOLDOUT_ITEMIZED_COST_RECONCILIATION_FAILED" in result.reason_codes
