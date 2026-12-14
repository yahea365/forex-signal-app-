"""ELIA 98 research ledger reconstructed from the 2026-12-13 audit session.

This is a provenance/status catalogue, not a claim that every research idea has
passed empirical validation. Unknown historical identities are intentionally
left unresolved. No live trading or ELIA QUANT state is modified here.
"""
from __future__ import annotations

from .research_architecture import get_research_architecture

RESEARCH_MANIFEST = {
    "manifest_id": "ELIA98-RESEARCH-2026-12-13",
    "revision_date": "2026-12-13",
    "project": "ELIA 98",
    "research_scope": {
        "disciplinary_architecture": "5x12",
        "method_registry": "METHOD-001..METHOD-070",
        "method_matrix": "12x12",
        "engine_count": 8,
        "horizons": ["SCALP", "SWING", "MULTI-DAY"],
        "symbols": ["EURUSD", "GBPUSD"],
        "output_contract": [
            "BUY/SELL/WAIT", "entry", "stop_loss", "TP1", "TP2", "TP3",
            "confidence", "validity", "reason", "invalidation",
            "snapshot_provenance"
        ],
    },
    "scientific_families": [
        {
            "family": 1,
            "name": "Mathematics, geometry and calculus",
            "status": "RESEARCH_FRAMEWORK_RETAINED",
            "scope": ["price geometry", "calculus", "continuous path analysis",
                      "Fibonacci research", "Price Action research"],
        },
        {
            "family": 2,
            "name": "Probability, statistics and information theory",
            "status": "RESEARCH_FRAMEWORK_RETAINED",
            "scope": ["probabilistic forecasting", "statistical inference",
                      "information-theoretic path selection", "calibration"],
        },
        {
            "family": 3,
            "name": "Physics and dynamical systems",
            "status": "RESEARCH_FRAMEWORK_RETAINED",
            "scope": ["continuous motion", "jumps", "regime switching",
                      "path dynamics", "multi-resolution coherence"],
        },
        {
            "family": 4,
            "name": "Signal processing and frequency analysis",
            "status": "RESEARCH_FRAMEWORK_RETAINED",
            "scope": ["signal/frequency processing", "spectral analysis",
                      "time-frequency representations"],
        },
        {
            "family": 5,
            "name": "Computational intelligence",
            "status": "RESEARCH_FRAMEWORK_RETAINED",
            "scope": ["machine learning", "neural models", "evolutionary and swarm optimization",
                      "model selection and evaluation"],
        },
    ],
    "method_identity_ledger": {
        "METHOD-001..007": {
            "status": "TITLE_RECOVERED_CONCEPTUAL_AUDIT",
            "note": "Historical titles were recovered; experimental validation is not established by this ledger.",
        },
        "METHOD-008..012": {
            "status": "UNRESOLVED",
            "note": "Do not infer, rename, or assign substitute historical identities.",
        },
        "METHOD-013..036": {
            "status": "PARTIAL_PROVENANCE",
            "note": "Prior records indicate earlier title recovery, but the complete title list is not available in the retrieved audit evidence.",
        },
        "METHOD-037..048": {
            "status": "CONFLICT_REVIEW_REQUIRED",
            "note": "Historical attribution conflicts remain to be resolved.",
        },
        "METHOD-049..058": {
            "status": "NOT_RECONSTRUCTED_IN_THIS_LEDGER",
            "note": "No identity or approval is inferred.",
        },
        "METHOD-059": {"status": "CONCEPTUALLY_AUDITED", "name": "Optimal Transport"},
        "METHOD-060": {"status": "CONCEPTUALLY_AUDITED", "name": "Functional Data Analysis"},
        "METHOD-061": {"status": "CONCEPTUALLY_AUDITED", "name": "Path-Dependent Risk and Drawdown"},
        "METHOD-062": {"status": "CONCEPTUALLY_AUDITED", "name": "Multi-Asset Joint Trajectory Modeling"},
        "METHOD-063": {"status": "CONCEPTUALLY_AUDITED", "name": "Causal Discovery"},
        "METHOD-064": {"status": "CONCEPTUALLY_AUDITED", "name": "Information-Theoretic Path Selection"},
        "METHOD-065": {"status": "THEORETICAL_COMPLEMENT", "name": "Adaptive Horizon"},
        "METHOD-066": {"status": "THEORETICAL_COMPLEMENT", "name": "Conditional Path Calibration"},
        "METHOD-067": {"status": "THEORETICAL_COMPLEMENT", "name": "Optimal Stopping"},
        "METHOD-068": {"status": "THEORETICAL_COMPLEMENT", "name": "Online Drift Detection"},
        "METHOD-069": {"status": "THEORETICAL_COMPLEMENT", "name": "Execution-Aware Path Modeling"},
        "METHOD-070": {"status": "THEORETICAL_COMPLEMENT", "name": "Multi-Resolution Coherence"},
    },
    "cross_cutting_context_layers": ["economics", "currency factors", "DXY", "economic news", "market sessions", "decision science", "risk governance"],
    "additional_research_blocks": [
        {"name": "Causal Machine Learning, Causal Discovery and Counterfactual Reasoning",
         "status": "THEORETICAL_RESEARCH_BLOCK",
         "scope": ["DML", "Causal Forests", "Meta-Learners", "Instrumental Variables",
                   "Difference-in-Differences", "Regression Discontinuity",
                   "Synthetic Control", "Mediation", "Heterogeneous Treatment Effects",
                   "Causal Policy Learning", "Causal Domain Adaptation",
                   "Invariant Causal Prediction"]},
        {"name": "Swarm Intelligence, Collective Intelligence and Evolutionary Optimization",
         "status": "THEORETICAL_META_OPTIMIZATION_LAYER",
         "scope": ["PSO", "ACO", "Artificial Bee Colony", "Genetic Algorithms",
                   "Differential Evolution", "Neuroevolution"],
         "constraint": "Not a ninth engine and not a replacement for the eight independent engines."},
        {"name": "Fibonacci and Price Action",
         "status": "RESEARCH_CANDIDATE_NOT_EMPIRICALLY_APPROVED",
         "constraint": "May be researched as inputs; must not dominate or replace the 5x12 multidisciplinary architecture."},
        {"name": "Price C FiboGroup",
         "status": "UNVERIFIED_NOT_AUDITED",
         "constraint": "Exact identity, definition, formula and source were not recoverable in the audit evidence; do not claim approval or implement as an established model."},
    ],
    "scientific_acceptance_gates": [
        {
            "gate": "MATHEMATICAL_VALIDITY",
            "required_evidence": "Exact definitions, dimensional consistency, derivation, numerical stability and reproducible implementation tests.",
            "status": "NOT_ASSESSED"
        },
        {
            "gate": "STATISTICAL_VALIDITY",
            "required_evidence": "Predefined hypotheses, adequate sample size, uncertainty intervals, multiple-testing controls and robustness checks.",
            "status": "NOT_ASSESSED"
        },
        {
            "gate": "OUT_OF_SAMPLE_AND_INFORMATION_VALUE",
            "required_evidence": "Chronological out-of-sample evaluation, leakage controls, baselines, ablation and conditional information-gain evidence.",
            "status": "NOT_ASSESSED"
        },
        {
            "gate": "TEMPORAL_INTEGRITY",
            "required_evidence": "Point-in-time data, timestamp ordering, label-horizon purging/embargo where required, and no future-data leakage.",
            "status": "NOT_ASSESSED"
        },
        {
            "gate": "ECONOMIC_VALIDITY",
            "required_evidence": "Net results after spread, commission, slippage and swap/funding where applicable, with execution constraints and drawdown reported.",
            "status": "NOT_ASSESSED"
        }
    ],
    "audit_and_acceptance": {
        "audit_stages": "AUDIT-001..AUDIT-177 (latest documented stage)",
        "latest_documented_stage": "AUDIT-177",
        "latest_stage_record": {
            "status": "IMPLEMENTED_ON_ISOLATED_BRANCH_CI_PENDING",
            "scope": [
                "harden label-contract input validation for horizon identity and duration types",
                "reject non-numeric quote prices and non-integer sample timestamps",
                "reject invalid stop/target ordering for BUY and SELL OHLC labels",
                "add edge-case regression tests for fail-closed behavior",
                "software-contract correctness is not historical experiment execution"
            ],
            "remaining": [
                "CI verification of AUDIT-177 changes",
                "implement and validate trading-time clock across session closures",
                "complete event replay and immutable label records from verified bid/ask ticks",
                "reconcile historical availability and point-in-time data vintages",
                "run cost-aware walk-forward and untouched out-of-sample experiments"
            ],
            "scientific_acceptance": "NOT_ACCEPTED"
        },
        "status_of_AUDIT-096..104": "SPECIFIED_THEORETICAL_NOT_EXECUTED_OR_EMPIRICALLY_ACCEPTED",
        "known_AUDIT-096_scope": [
            "historical method recovery", "OHLC/Bid/Ask/Spread/Tick validation",
            "slippage and transaction costs", "news and DXY", "volatility and session context",
            "point-in-time controls", "baseline freeze", "reproducible experiment identity",
            "staged tests", "acceptance metrics"
        ],
        "known_AUDIT-097..104_scope": [
            "dual-software benchmark", "shared snapshot and signal contract",
            "shadow comparison", "release gate", "dependency elimination",
            "independent data pipeline", "eight-engine specification",
            "Android/backend validation", "first live-comparison gate"
        ],
        "acceptance_gates": [
            "historical identity and provenance",
            "data quality and point-in-time integrity",
            "mathematical and implementation correctness",
            "reproducible out-of-sample evidence",
            "operational and release safety"
        ],
        "test_inventory": {
            "designed_tests": 31,
            "experimentally_validated_tests_recorded": 0,
            "overall_empirical_status": "NOT_VALIDATED"
        },
        "required_status_vocabulary": [
            "SPECIFIED", "IMPLEMENTED", "EXECUTED", "REPRODUCED", "ACCEPTED"
        ],
    },
    "market_and_system_constraints": {
        "data": "Read-only shared ELIA QUANT market snapshot for EURUSD/GBPUSD; no independent provider polling or separate JForex account is required by ELIA 98",
        "timeframes": ["M5", "M15", "H1", "H4", "D1", "W1"],
        "validation": ["timestamp freshness", "closed OHLC bars", "Bid/Ask",
                       "spread", "tick provenance", "slippage", "costs"],
        "macro_context": ["DXY", "economic news", "currency strength", "volatility", "session"],
        "no_synthetic_prices": True,
        "no_fabricated_signals": True,
        "no_broker_orders": True,
        "no_automatic_execution": True,
        "ELIA_QUANT_immutable": True,
        "independent_signal_history_and_settings": True,
    },
    "engine_policy": {
        "engines": [f"ENGINE-{i:02d}" for i in range(1, 9)],
        "independence_required": True,
        "all_engines_must_be_evaluated_when_inputs_are_valid": True,
        "evaluation_status": "RESEARCH_SHADOW_PROTOTYPES_ACTIVE_NOT_SCIENTIFICALLY_APPROVED",
        "registered_slots_are_not_active_engines": False,
        "activation_mode": "RESEARCH_SHADOW_ONLY",
        "prototype_status": "UNVALIDATED_HEURISTIC_CANDIDATES",
        "decision_aggregation_enabled": False,
        "broker_execution_enabled": False,
        "wait_is_a_valid_engine_result_not_deactivation": True,
        "registered_output_slots_per_full_run": 48,
        "empirical_accuracy_claim": "PROHIBITED_UNTIL_REPRODUCIBLE_OUT_OF_SAMPLE_VALIDATION",
        "historical_METHOD_mapping": "UNRESOLVED_UNLESS_PRIMARY_EVIDENCE_RECOVERED",
    },
}

def get_research_manifest() -> dict:
    """Return a fresh JSON-safe copy of the audit ledger."""
    import copy
    manifest = copy.deepcopy(RESEARCH_MANIFEST)
    manifest["research_architecture"] = get_research_architecture()
    return manifest
