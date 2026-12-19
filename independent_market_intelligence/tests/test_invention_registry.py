import hashlib
import json
import sqlite3
from datetime import datetime, timedelta

from app.research.invention_cycle import Component, ResearchContext
from app.research.invention_registry import InventionRegistry
from app.research.invention_orchestrator import run_persisted_invention_cycle


def context():
    return ResearchContext("SCALP", "EURUSD", "LONDON", "TREND", "snap-registry-1")


def evidence():
    return {
        "evidence_ids": ["bars:2026-12-19:M5"],
        "provenance": {"source": "immutable-shadow-fixture", "as_of": "2026-12-19T10:00:00Z"},
        "unresolved_scientific_gaps": [{
            "description": "Unmodeled volatility transition",
            "severity": 0.7,
            "target": "improve calibrated probability",
        }],
    }


def components():
    return [
        Component("volatility", "statistical_method", "1.0", "Estimate volatility state",
                  "ohlc", "volatility_state"),
        Component("entropy", "science", "1.0", "Measure return uncertainty",
                  "returns", "entropy_state"),
    ]


def costed_pairs(rows, prefix):
    pairs = []
    for index, row in enumerate(rows):
        timestamp = row["timestamp"]
        def leg(side, net):
            return {
                "trade_id": f"{prefix}-{side}-{index}", "timestamp": timestamp,
                "gross_return_bps": float(net) + 2.0,
                "spread_cost_bps": 1.0, "commission_cost_bps": 0.5,
                "slippage_cost_bps": 0.5, "financing_cost_bps": 0.0,
                "cost_model_id": "registry-cost-model", "cost_model_version": "v1",
                "source_ids": ["registry-fill-ledger", "registry-broker-costs"],
                "closed": True,
            }
        pairs.append({"pair_id": f"{prefix}-pair-{index}", "timestamp": timestamp,
                      "candidate": leg("candidate", row["candidate_net_bps"]),
                      "baseline": leg("baseline", row["baseline_net_bps"])})
    return pairs


def opportunity_ledger(costed, prefix, eligible_extra=150):
    rows = []
    for pair in costed:
        rows.append({
            "opportunity_id": pair["pair_id"], "timestamp": pair["timestamp"],
            "eligible": True, "accepted": True,
            "candidate_trade_id": pair["candidate"]["trade_id"],
            "source_ids": ["registry-opportunity-ledger"],
            "family": "SCALP", "symbol": "EURUSD",
            "session": "LONDON", "regime": "TREND",
        })
    last = max(datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
               for row in rows)
    for index in range(eligible_extra):
        rows.append({
            "opportunity_id": f"{prefix}-unaccepted-{index}",
            "timestamp": (last + timedelta(seconds=index + 1)).isoformat(),
            "eligible": True, "accepted": False, "candidate_trade_id": "",
            "source_ids": ["registry-opportunity-ledger"],
            "family": "SCALP", "symbol": "EURUSD",
            "session": "LONDON", "regime": "TREND",
        })
    return rows


def evaluation(bundle_id, invention_id):
    gates = (
        "math", "statistics", "out_of_sample", "information_leakage",
        "temporal_alignment", "economic_net_costs", "baseline_comparison",
        "outcome_metrics_reconciled", "reproducibility",
    )
    gate_evidence = {}
    for gate in gates:
        artifact = {"gate": gate, "result": "PASS", "fixture": "registry-test-evidence-v1"}
        digest = hashlib.sha256(json.dumps(
            artifact, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()).hexdigest()
        gate_evidence[gate] = {
            "passed": True, "artifact_id": f"registry-artifact:{gate}",
            "artifact": artifact, "artifact_sha256": digest,
            "evaluator_id": "registry-test-evaluator",
            "evaluated_at": "2026-01-01T00:00:00Z",
            "invention_id": invention_id, "preregistration_id": "prereg-v1",
        }
    return {
        "gate_evidence": gate_evidence,
        "evaluation_scope": {"family": "SCALP", "symbol": "EURUSD",
                             "session": "LONDON", "regime": "TREND",
                             "baseline_id": "baseline-v1",
                             "preregistration_id": "prereg-v1"},
        "evidence_bundle_id": bundle_id,
        "gates": {gate: True for gate in (
            "math", "statistics", "out_of_sample", "information_leakage",
            "temporal_alignment", "economic_net_costs", "baseline_comparison",
            "outcome_metrics_reconciled", "reproducibility")},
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
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "holdout_costed_pairs": costed_pairs([
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)], "registry-holdout"),
        "holdout_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 8},
        "baseline_paired_outcomes": [
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)
        ],
        "baseline_costed_pairs": costed_pairs([
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)], "registry-oos"),
        "baseline_bootstrap": {"block_length": 5, "bootstrap_samples": 1200, "seed": 7},
        "opportunity_ledger": opportunity_ledger(costed_pairs([
            {"timestamp": f"2026-01-{1 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)], "registry-oos"), "registry-oos"),
        "holdout_opportunity_ledger": opportunity_ledger(costed_pairs([
            {"timestamp": f"2026-01-{8 + i // 24:02d}T{i % 24:02d}:00:00Z",
             "candidate_net_bps": 5.5 if i % 5 else -2.0, "baseline_net_bps": 1.0}
            for i in range(150)], "registry-holdout"), "registry-holdout"),
        "metrics": {"net_expectancy_bps": 4.0},
    }


def test_need_invention_and_evaluation_registry_is_idempotent_and_append_only():
    db = sqlite3.connect(":memory:")
    registry = InventionRegistry(db)
    first = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1",
        evaluation_evidence_by_invention={},
    )
    invention_id = first["cycle"]["inventions"][0]["invention_id"]
    request = evaluation("holdout-v1", invention_id)
    second = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1",
        evaluation_evidence_by_invention={invention_id: request},
    )
    third = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1",
        evaluation_evidence_by_invention={invention_id: request},
    )

    assert first["registry_counts"] == {"cycles": 1, "needs": 1, "inventions": 1, "evaluations": 0}
    assert second["registry_counts"] == {"cycles": 1, "needs": 1, "inventions": 1, "evaluations": 1}
    assert third["registry_counts"] == {"cycles": 1, "needs": 1, "inventions": 1, "evaluations": 1}
    assert first["cycle_persisted"] is True
    assert second["cycle_persisted"] is False
    assert second["evaluation_persistence"][0]["persisted"] is True
    assert third["evaluation_persistence"][0]["persisted"] is False
    assert third["evaluation_history_counts"][invention_id] == 1
    assert second["production_promotion_enabled"] is False
    assert second["signal_delivery_enabled"] is False
    assert second["trade_execution_enabled"] is False

    # A new independently identified holdout bundle is retained as a separate evaluation.
    new_bundle = dict(request)
    new_bundle["evidence_bundle_id"] = "holdout-v2"
    fourth = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1",
        evaluation_evidence_by_invention={invention_id: new_bundle},
    )
    assert fourth["registry_counts"]["evaluations"] == 2
    db.close()


def test_need_identity_collision_is_rejected_not_silently_overwritten():
    from app.research.invention_cycle import NeedSignal, NeedType

    db = sqlite3.connect(":memory:")
    registry = InventionRegistry(db)
    original = NeedSignal("detector", NeedType.SCIENTIFIC_GAP, context(),
                          ("ev-1",), "Gap", 0.5, "Improve calibration", {"source": "A"})
    changed_provenance = NeedSignal("detector", NeedType.SCIENTIFIC_GAP, context(),
                                    ("ev-1",), "Gap", 0.5, "Improve calibration", {"source": "B"})
    assert registry.register_need(original)
    assert original.need_id != changed_provenance.need_id
    assert registry.register_need(changed_provenance)
    assert registry.counts()["needs"] == 2
    db.close()


def test_shadow_pipeline_runs_and_persists_invention_cycle_in_same_audit_database(tmp_path):
    from app.research.shadow_event_store import ShadowEventStore
    from app.research.shadow_pipeline import run_shadow_pipeline

    store = ShadowEventStore(tmp_path / "pipeline.sqlite")
    request = {
        "context": context(),
        "evidence": evidence(),
        "components": components(),
        "baseline_id": "baseline-v1",
        "preregistration_id": "prereg-v1",
    }
    report = run_shadow_pipeline(store, [], [], {}, [], {}, {}, {},
                                 invention_cycle_request=request)
    audit = report["invention_cycle_audit"]
    central = report["central_research_audit"]
    assert central["invention_cycle_executed"] is True
    assert central["invention_registry"]["cycles"] == 1
    assert central["production_promotion_enabled"] is False
    assert audit["registry_counts"]["cycles"] == 1
    assert audit["registry_counts"]["needs"] == 1
    assert audit["registry_counts"]["inventions"] == 1
    assert audit["registry_counts"]["evaluations"] == 0
    assert audit["status"] == "SHADOW_RESEARCH_ONLY"
    assert report["signal_delivery_enabled"] is False
    assert report["trade_execution_enabled"] is False
    store.close()


def test_changed_research_evidence_creates_a_new_cycle_and_need_lineage():
    db = sqlite3.connect(":memory:")
    registry = InventionRegistry(db)
    original = evidence()
    revised = evidence()
    revised["unresolved_scientific_gaps"][0]["severity"] = 0.9
    first = run_persisted_invention_cycle(
        registry, context(), original, components(), "baseline-v1", "prereg-v1"
    )
    second = run_persisted_invention_cycle(
        registry, context(), revised, components(), "baseline-v1", "prereg-v1"
    )
    assert first["cycle"]["cycle_id"] != second["cycle"]["cycle_id"]
    assert second["registry_counts"] == {
        "cycles": 2, "needs": 2, "inventions": 2, "evaluations": 0
    }
    db.close()


def test_orchestrator_builds_temporal_manifest_from_explicit_source_observations():
    db = sqlite3.connect(":memory:")
    registry = InventionRegistry(db)
    first = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1"
    )
    invention_id = first["cycle"]["inventions"][0]["invention_id"]
    supplied = evaluation("source-observations-v1", invention_id)
    supplied.pop("temporal_evidence_manifest")
    supplied["snapshot_time"] = "2026-12-19T10:00:00Z"
    supplied["source_observations"] = [{
        "evidence_id": "bars-20261219-001",
        "source_id": "vendor-bars-v1",
        "observed_at": "2026-12-19T09:59:30Z",
    }]
    report = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1",
        evaluation_evidence_by_invention={invention_id: supplied},
    )
    assert report["evaluation_persistence"][0]["status"] == "VALIDATION_CANDIDATE", report["evaluation_persistence"][0]
    assert report["registry_counts"]["evaluations"] == 1
    db.close()


def test_orchestrator_does_not_infer_missing_source_observation_time():
    db = sqlite3.connect(":memory:")
    registry = InventionRegistry(db)
    first = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1"
    )
    invention_id = first["cycle"]["inventions"][0]["invention_id"]
    supplied = evaluation("missing-observed-at-v1", invention_id)
    supplied.pop("temporal_evidence_manifest")
    supplied["snapshot_time"] = "2026-12-19T10:00:00Z"
    supplied["source_observations"] = [{
        "evidence_id": "bars-1", "source_id": "vendor-bars-v1",
    }]
    report = run_persisted_invention_cycle(
        registry, context(), evidence(), components(), "baseline-v1", "prereg-v1",
        evaluation_evidence_by_invention={invention_id: supplied},
    )
    reasons = report["evaluation_persistence"][0]["reason_codes"]
    assert "INCOMPLETE_TEMPORAL_PROVENANCE:0" in reasons
    assert report["evaluation_persistence"][0]["status"] == "REJECTED"
    db.close()
