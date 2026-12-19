"""Independent invention cycle: need detection, compositional invention, and gated evaluation.

Research-only by design. This module never emits live trade instructions, changes
incumbents, or promotes an invention into a production decision engine.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from datetime import datetime
from hashlib import sha256
from itertools import combinations
import json
from math import isfinite
from typing import Any, Iterable, Mapping, Sequence
from .temporal_evidence import audit_temporal_evidence
from .baseline_bootstrap import PairedNetOutcome, compare_against_baseline
from .multiple_testing import holm_bonferroni
from .cost_reconciliation import reconcile_costed_pairs, verify_net_rows_match_costed
from .outcome_metrics import compute_outcome_metrics


FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")


class NeedType(str, Enum):
    SCIENTIFIC_GAP = "SCIENTIFIC_GAP"
    PERFORMANCE_GAP = "PERFORMANCE_GAP"
    MARKET_BEHAVIOR_GAP = "MARKET_BEHAVIOR_GAP"


class InventionStatus(str, Enum):
    HYPOTHESIS = "HYPOTHESIS"
    RESEARCH_ONLY = "RESEARCH_ONLY"
    REJECTED = "REJECTED"
    NEEDS_MORE_DATA = "NEEDS_MORE_DATA"
    VALIDATION_CANDIDATE = "VALIDATION_CANDIDATE"
    SCIENTIFICALLY_APPROVED = "SCIENTIFICALLY_APPROVED"


@dataclass(frozen=True)
class ResearchContext:
    family: str
    symbol: str
    session: str
    regime: str
    snapshot_id: str
    event_state: str | None = None

    def validate(self) -> None:
        if self.family not in FAMILIES:
            raise ValueError(f"Unknown family: {self.family}")
        for key in ("symbol", "session", "regime", "snapshot_id"):
            if not getattr(self, key) or getattr(self, key) == "UNKNOWN":
                raise ValueError(f"Missing context dimension: {key}")
        if self.event_state is not None and self.event_state not in (
            "NORMAL", "PRE_EVENT", "RELEASE", "POST_EVENT"
        ):
            raise ValueError("Invalid event_state context dimension")


@dataclass(frozen=True)
class NeedSignal:
    detector_id: str
    need_type: NeedType
    context: ResearchContext
    evidence_ids: tuple[str, ...]
    description: str
    severity: float
    measurable_target: str
    provenance: Mapping[str, str] = field(default_factory=dict)

    @property
    def need_id(self) -> str:
        identity = "|".join((self.detector_id, self.need_type.value,
            self.context.family, self.context.symbol, self.context.session,
            self.context.regime, self.context.snapshot_id,
            str(self.context.event_state),
            ",".join(self.evidence_ids), self.description, self.measurable_target,
            str(self.severity), repr(sorted(self.provenance.items()))))
        return "NEED-" + sha256(identity.encode()).hexdigest()[:16]

    def validate(self) -> None:
        self.context.validate()
        if not self.detector_id or not self.evidence_ids or not self.description.strip():
            raise ValueError("Need requires detector, evidence, and description")
        if not 0 <= self.severity <= 1:
            raise ValueError("severity must be in [0,1]")
        if not self.measurable_target.strip():
            raise ValueError("Need must have a measurable target")


class NeedDetector:
    """Three separate detector classes; each returns evidence-backed research needs."""

    detector_id: str
    need_type: NeedType

    def detect(self, context: ResearchContext, evidence: Mapping[str, Any]) -> list[NeedSignal]:
        raise NotImplementedError

    def _need(self, context: ResearchContext, evidence: Mapping[str, Any],
              description: str, severity: float, target: str) -> NeedSignal:
        ids = tuple(str(x) for x in evidence.get("evidence_ids", ()) if x)
        need = NeedSignal(self.detector_id, self.need_type, context, ids,
                          description, severity, target,
                          {str(k): str(v) for k, v in evidence.get("provenance", {}).items()})
        need.validate()
        return need


class ScientificGapDetector(NeedDetector):
    detector_id = "need_detector.scientific_gap.v1"
    need_type = NeedType.SCIENTIFIC_GAP

    def detect(self, context: ResearchContext, evidence: Mapping[str, Any]) -> list[NeedSignal]:
        gaps = evidence.get("unresolved_scientific_gaps", [])
        return [self._need(context, evidence, str(g["description"]),
                           float(g.get("severity", .5)), str(g["target"]))
                for g in gaps if isinstance(g, Mapping) and g.get("description") and g.get("target")]


class PerformanceGapDetector(NeedDetector):
    detector_id = "need_detector.performance_gap.v1"
    need_type = NeedType.PERFORMANCE_GAP

    def detect(self, context: ResearchContext, evidence: Mapping[str, Any]) -> list[NeedSignal]:
        # Only closed, OOS, net-of-cost outcome summaries can trigger this detector.
        summary = evidence.get("oos_closed_net_performance")
        if not isinstance(summary, Mapping) or summary.get("is_oos") is not True:
            return []
        n = int(summary.get("n", 0))
        floor = float(evidence.get("minimum_sample", 30))
        threshold = float(evidence.get("net_expectancy_floor_bps", 0))
        expectancy = float(summary.get("net_expectancy_bps", 0))
        if n < floor or expectancy >= threshold:
            return []
        return [self._need(context, evidence,
                           "Validated OOS net performance is below its preregistered floor",
                           min(1.0, abs(expectancy-threshold)/max(abs(threshold), 10)),
                           "Improve OOS net expectancy without reducing candidate coverage")]


class MarketBehaviorGapDetector(NeedDetector):
    detector_id = "need_detector.market_behavior_gap.v1"
    need_type = NeedType.MARKET_BEHAVIOR_GAP

    def detect(self, context: ResearchContext, evidence: Mapping[str, Any]) -> list[NeedSignal]:
        behaviors = evidence.get("unmodeled_market_behaviors", [])
        return [self._need(context, evidence, str(x["description"]),
                           float(x.get("severity", .6)), str(x["target"]))
                for x in behaviors if isinstance(x, Mapping) and x.get("description") and x.get("target")]


@dataclass(frozen=True)
class Component:
    component_id: str
    kind: str  # indicator, statistical_method, science, model, data_transform, risk_measure
    version: str
    hypothesis: str
    input_contract: str
    output_contract: str
    known_limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class Invention:
    invention_id: str
    context: ResearchContext
    need_ids: tuple[str, ...]
    components: tuple[Component, ...]
    composition: tuple[str, ...]
    hypothesis: str
    target_metric: str
    baseline_id: str
    preregistration_id: str
    status: InventionStatus = InventionStatus.HYPOTHESIS
    research_only: bool = True

    def validate(self) -> None:
        self.context.validate()
        if len(self.components) < 2:
            raise ValueError("A combination invention must contain at least two components")
        ids = [c.component_id for c in self.components]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate components are not allowed")
        if not self.need_ids or not self.hypothesis.strip() or not self.target_metric.strip():
            raise ValueError("Invention needs traceable needs, hypothesis, and target metric")
        if not self.baseline_id or not self.preregistration_id:
            raise ValueError("Baseline and preregistration are mandatory")
        if self.status == InventionStatus.SCIENTIFICALLY_APPROVED and self.research_only:
            # Approval here means research approval only, never production promotion.
            return


class InventionComposer:
    """Creates novel multi-component candidates; never silently promotes them."""

    def compose(self, needs: Sequence[NeedSignal], components: Sequence[Component],
                baseline_id: str, preregistration_id: str,
                max_components: int = 5) -> list[Invention]:
        if not needs or not components:
            return []
        for n in needs:
            n.validate()
        ctx = needs[0].context
        if any(n.context != ctx for n in needs):
            raise ValueError("Cannot mix family/symbol/session/regime/snapshot contexts")
        if max_components < 2:
            raise ValueError("max_components must be >= 2")
        usable = [c for c in components if c.component_id and c.version and
                  c.input_contract and c.output_contract and c.hypothesis]
        results: list[Invention] = []
        # Generate bounded multi-disciplinary combinations, not just fixed indicator pairs.
        for size in range(2, min(max_components, len(usable)) + 1):
            for combo in combinations(usable, size):
                kinds = {c.kind for c in combo}
                if len(kinds) < 2:
                    continue
                names = tuple(c.component_id for c in combo)
                component_identity = tuple(
                    (c.component_id, c.kind, c.version, c.input_contract,
                     c.output_contract, c.hypothesis, c.known_limitations)
                    for c in combo
                )
                need_ids = tuple(sorted({n.need_id for n in needs}))
                digest_input = repr((component_identity, need_ids, ctx, baseline_id,
                                     preregistration_id))
                digest = sha256(digest_input.encode()).hexdigest()[:16]
                invention = Invention(
                    invention_id=f"INV-{digest}", context=ctx,
                    need_ids=need_ids,
                    components=combo,
                    composition=tuple(f"{c.component_id}@{c.version}" for c in combo),
                    hypothesis="; ".join(c.hypothesis for c in combo),
                    target_metric="; ".join(sorted({n.measurable_target for n in needs})),
                    baseline_id=baseline_id, preregistration_id=preregistration_id)
                invention.validate()
                results.append(invention)
        return results


@dataclass(frozen=True)
class EvaluationResult:
    invention_id: str
    status: InventionStatus
    gates: Mapping[str, bool]
    reason_codes: tuple[str, ...]
    metrics: Mapping[str, float]
    sample_size: int
    research_only: bool = True
    production_promotion: bool = False


def _audit_gate_evidence(evidence: Mapping[str, Any], invention: Invention
                         ) -> tuple[dict[str, bool], list[str]]:
    """Verify scoped, content-hashed audit artifacts for every scientific gate."""
    raw = evidence.get("gate_evidence")
    gates: dict[str, bool] = {}
    reasons: list[str] = []
    for gate in InventionEvaluator.REQUIRED_GATES:
        record = raw.get(gate) if isinstance(raw, Mapping) else None
        valid = isinstance(record, Mapping)
        if not valid:
            reasons.append(f"GATE_EVIDENCE_MISSING:{gate}")
            gates[gate] = False
            continue
        artifact = record.get("artifact")
        try:
            if not isinstance(artifact, Mapping) or not artifact:
                raise ValueError("ARTIFACT_PAYLOAD_MISSING")
            canonical = json.dumps(artifact, sort_keys=True, separators=(",", ":"),
                                   allow_nan=False)
            digest = sha256(canonical.encode("utf-8")).hexdigest()
            if record.get("artifact_sha256") != digest:
                raise ValueError("ARTIFACT_HASH_MISMATCH")
            if artifact.get("gate") != gate or artifact.get("result") != "PASS":
                raise ValueError("ARTIFACT_GATE_RESULT_MISMATCH")
            if record.get("passed") is not True:
                raise ValueError("GATE_NOT_PASSED")
            if record.get("invention_id") != invention.invention_id:
                raise ValueError("GATE_INVENTION_SCOPE_MISMATCH")
            if record.get("preregistration_id") != invention.preregistration_id:
                raise ValueError("GATE_PREREGISTRATION_SCOPE_MISMATCH")
            if not str(record.get("artifact_id", "")).strip():
                raise ValueError("ARTIFACT_ID_MISSING")
            if not str(record.get("evaluator_id", "")).strip():
                raise ValueError("EVALUATOR_ID_MISSING")
            evaluated_at = datetime.fromisoformat(
                str(record.get("evaluated_at", "")).replace("Z", "+00:00")
            )
            if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
                raise ValueError("GATE_EVALUATION_TIMEZONE_MISSING")
            gates[gate] = True
        except (TypeError, ValueError) as exc:
            gates[gate] = False
            reasons.append(f"GATE_EVIDENCE_INVALID:{gate}:{str(exc)}")
    return gates, reasons


class InventionEvaluator:
    """Conservative acceptance gates over preregistered OOS and paired baseline evidence."""

    REQUIRED_GATES = ("math", "statistics", "out_of_sample", "information_leakage",
                      "temporal_alignment", "economic_net_costs", "baseline_comparison",
                      "outcome_metrics_reconciled", "reproducibility")

    def evaluate(self, invention: Invention, evidence: Mapping[str, Any],
                 minimum_sample: int = 100, minimum_expectancy_bps: float = 0.0,
                 minimum_profit_factor: float = 1.05) -> EvaluationResult:
        invention.validate()
        gates, gate_evidence_reasons = _audit_gate_evidence(evidence, invention)
        reasons = list(gate_evidence_reasons)
        reasons.extend(f"GATE_FAILED:{name}" for name, passed in gates.items() if not passed)
        expected_scope = {
            "family": invention.context.family,
            "symbol": invention.context.symbol,
            "session": invention.context.session,
            "regime": invention.context.regime,
            "baseline_id": invention.baseline_id,
            "preregistration_id": invention.preregistration_id,
        }
        if invention.context.event_state is not None:
            expected_scope["event_state"] = invention.context.event_state
        supplied_scope = evidence.get("evaluation_scope")
        scope_matches = isinstance(supplied_scope, Mapping) and all(
            supplied_scope.get(key) == value for key, value in expected_scope.items()
        )
        gates["evaluation_scope"] = scope_matches
        if not scope_matches:
            reasons.append("EVALUATION_SCOPE_MISSING_OR_MISMATCHED")
        temporal_audit = audit_temporal_evidence(evidence.get("temporal_evidence_manifest"))
        reasons.extend(temporal_audit["reason_codes"])
        n = int(evidence.get("sample_size", 0))
        if n < minimum_sample:
            reasons.append("INSUFFICIENT_OOS_SAMPLE")
        if evidence.get("closed_outcomes_only") is not True:
            reasons.append("OUTCOMES_NOT_CLOSED_ONLY")
        if evidence.get("preregistered") is not True:
            reasons.append("NOT_PREREGISTERED")
        if evidence.get("net_of_all_costs") is not True:
            reasons.append("COSTS_NOT_FULLY_INCLUDED")

        # Itemized cost ledgers are mandatory for both OOS and later holdout.
        # A boolean claim or caller-supplied net bps cannot satisfy this gate.
        baseline_cost_valid = False
        holdout_cost_valid = False
        baseline_cost_audit = None
        holdout_cost_audit = None
        paired: list[PairedNetOutcome] = []
        holdout_paired: list[PairedNetOutcome] = []

        # A caller-supplied boolean is not proof: compute paired net baseline edge.
        baseline_report = None
        paired_raw = evidence.get("baseline_paired_outcomes")
        try:
            if not isinstance(paired_raw, list):
                raise ValueError("PAIRED_BASELINE_EVIDENCE_MISSING")
            paired = [PairedNetOutcome(
                timestamp=str(item["timestamp"]),
                candidate_net_bps=float(item["candidate_net_bps"]),
                baseline_net_bps=float(item["baseline_net_bps"]),
            ) for item in paired_raw]
            config = evidence.get("baseline_bootstrap", {})
            if not isinstance(config, Mapping):
                raise ValueError("INVALID_BASELINE_BOOTSTRAP_CONFIG")
            baseline_report = compare_against_baseline(
                paired,
                block_length=int(config.get("block_length", 5)),
                bootstrap_samples=int(config.get("bootstrap_samples", 1200)),
                confidence_level=float(config.get("confidence_level", .95)),
                seed=int(config.get("seed", 20261219)),
                minimum_observations=minimum_sample,
            )
            # Reconcile caller-declared sample size and expectancy with the
            # actual paired OOS observations; summary metadata cannot override them.
            if n != int(baseline_report["n"]):
                reasons.append("OOS_SAMPLE_SIZE_DOES_NOT_MATCH_PAIRED_OUTCOMES")
            declared_expectancy = float(evidence.get("metrics", {}).get("net_expectancy_bps", 0))
            computed_expectancy = float(baseline_report["candidate_mean_net_bps"])
            if not isfinite(declared_expectancy) or abs(declared_expectancy - computed_expectancy) > 1e-8:
                reasons.append("NET_EXPECTANCY_DOES_NOT_MATCH_PAIRED_OUTCOMES")
            gates["baseline_comparison"] = (
                gates["baseline_comparison"]
                and baseline_report["positive_edge_supported"] is True
                and n == int(baseline_report["n"])
                and isfinite(declared_expectancy)
                and abs(declared_expectancy - computed_expectancy) <= 1e-8
            )
            if not gates["baseline_comparison"]:
                reasons.append("BASELINE_NET_EDGE_NOT_CONFIRMED")
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            gates["baseline_comparison"] = False
            reasons.append(f"BASELINE_COMPARISON_INVALID:{str(exc)}")

        metrics_raw = evidence.get("metrics", {})
        metric_names = ("net_expectancy_bps", "profit_factor", "win_rate", "coverage", "drawdown")
        try:
            metrics = {k: float(metrics_raw.get(k, 0)) for k in metric_names}
        except (TypeError, ValueError):
            metrics = {k: 0.0 for k in metric_names}
            reasons.append("INVALID_METRIC_VALUE")
        if not all(isfinite(value) for value in metrics.values()):
            reasons.append("NON_FINITE_METRIC_VALUE")
        if not 0 <= metrics["win_rate"] <= 1 or not 0 <= metrics["coverage"] <= 1:
            reasons.append("METRIC_OUT_OF_RANGE")
        if metrics["profit_factor"] < 0 or metrics["drawdown"] < 0:
            reasons.append("INVALID_RISK_OR_PROFIT_FACTOR")
        if baseline_report is not None:
            metrics["baseline_net_edge_bps"] = float(baseline_report["mean_paired_net_edge_bps"])
            metrics["baseline_ci_lower_bps"] = float(baseline_report["ci_lower_bps"])
            metrics["baseline_ci_upper_bps"] = float(baseline_report["ci_upper_bps"])
            metrics["baseline_p_value"] = float(baseline_report["empirical_two_sided_p_value"])
        # Compute family-wise correction from the complete preregistered family.
        # A caller-supplied boolean is not accepted as statistical evidence.
        try:
            p_values = evidence.get("preregistered_p_values")
            candidate_index = int(evidence.get("candidate_hypothesis_index", -1))
            if not isinstance(p_values, list) or not p_values:
                raise ValueError("COMPLETE_PREREGISTERED_P_VALUE_FAMILY_MISSING")
            if not 0 <= candidate_index < len(p_values):
                raise ValueError("CANDIDATE_HYPOTHESIS_INDEX_INVALID")
            if baseline_report is None:
                raise ValueError("PAIRED_BASELINE_TEST_REQUIRED_FOR_MULTIPLICITY")
            registered_candidate_p = float(p_values[candidate_index])
            computed_candidate_p = float(baseline_report["empirical_two_sided_p_value"])
            if abs(registered_candidate_p - computed_candidate_p) > 1e-9:
                raise ValueError("CANDIDATE_P_VALUE_DOES_NOT_MATCH_PAIRED_BASELINE_TEST")
            correction = holm_bonferroni(p_values, alpha=.05)
            adjusted_p = float(correction["adjusted_p_values"][candidate_index])
            metrics["holm_adjusted_p_value"] = adjusted_p
            metrics["hypotheses_tested"] = float(len(p_values))
            if adjusted_p > .05:
                reasons.append("MULTIPLE_TESTING_NOT_SIGNIFICANT_AFTER_HOLM")
        except (TypeError, ValueError, OverflowError) as exc:
            reasons.append(f"MULTIPLE_TESTING_EVIDENCE_INVALID:{str(exc)}")
        # Independently re-evaluate on a later, separately supplied holdout window.
        # The legacy boolean is not accepted as proof of holdout independence.
        holdout_report = None
        try:
            holdout_raw = evidence.get("holdout_paired_outcomes")
            if not isinstance(holdout_raw, list):
                raise ValueError("HOLDOUT_PAIRED_EVIDENCE_MISSING")
            holdout_paired = [PairedNetOutcome(
                timestamp=str(item["timestamp"]),
                candidate_net_bps=float(item["candidate_net_bps"]),
                baseline_net_bps=float(item["baseline_net_bps"]),
            ) for item in holdout_raw]
            holdout_config = evidence.get("holdout_bootstrap", evidence.get("baseline_bootstrap", {}))
            if not isinstance(holdout_config, Mapping):
                raise ValueError("INVALID_HOLDOUT_BOOTSTRAP_CONFIG")
            holdout_report = compare_against_baseline(
                holdout_paired,
                block_length=int(holdout_config.get("block_length", 5)),
                bootstrap_samples=int(holdout_config.get("bootstrap_samples", 1200)),
                confidence_level=float(holdout_config.get("confidence_level", .95)),
                seed=int(holdout_config.get("seed", 20261220)),
                minimum_observations=minimum_sample,
            )
            if baseline_report is None:
                raise ValueError("OOS_BASELINE_WINDOW_REQUIRED")
            if holdout_report["window_start_utc"] <= baseline_report["window_end_utc"]:
                raise ValueError("HOLDOUT_MUST_BE_STRICTLY_AFTER_OOS_WINDOW")
            if evidence.get("holdout_preregistered_before_opening") is not True:
                raise ValueError("HOLDOUT_NOT_PREREGISTERED_BEFORE_OPENING")
            gates["independent_holdout"] = holdout_report["positive_edge_supported"] is True
            if not gates["independent_holdout"]:
                reasons.append("HOLDOUT_NET_EDGE_NOT_CONFIRMED")
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            gates["independent_holdout"] = False
            reasons.append(f"INDEPENDENT_HOLDOUT_INVALID:{str(exc)}")

        # Reconcile costs independently from statistical diagnostics so a missing
        # ledger cannot suppress useful baseline/holdout failure reasons.
        try:
            costed, baseline_cost_audit = reconcile_costed_pairs(
                evidence.get("baseline_costed_pairs"))
            if not verify_net_rows_match_costed(paired, costed):
                raise ValueError("BASELINE_NET_ROWS_DO_NOT_MATCH_ITEMIZED_COST_LEDGER")
            baseline_cost_valid = True
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            reasons.append(f"BASELINE_ITEMIZED_COST_RECONCILIATION_INVALID:{str(exc)}")
        try:
            holdout_costed, holdout_cost_audit = reconcile_costed_pairs(
                evidence.get("holdout_costed_pairs"))
            if not verify_net_rows_match_costed(holdout_paired, holdout_costed):
                raise ValueError("HOLDOUT_NET_ROWS_DO_NOT_MATCH_ITEMIZED_COST_LEDGER")
            holdout_cost_valid = True
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            reasons.append(f"HOLDOUT_ITEMIZED_COST_RECONCILIATION_INVALID:{str(exc)}")

        # Recompute all reported performance metrics from the same closed,
        # cost-reconciled OOS and independent holdout ledgers.
        oos_outcome_metrics = None
        holdout_outcome_metrics = None
        declared_metrics_match = True
        try:
            oos_outcome_metrics = compute_outcome_metrics(
                evidence.get("baseline_costed_pairs"),
                evidence.get("opportunity_ledger"), expected_scope)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            reasons.append(f"OOS_OUTCOME_METRICS_INVALID:{str(exc)}")
            declared_metrics_match = False
        try:
            holdout_outcome_metrics = compute_outcome_metrics(
                evidence.get("holdout_costed_pairs"),
                evidence.get("holdout_opportunity_ledger"), expected_scope)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            reasons.append(f"HOLDOUT_OUTCOME_METRICS_INVALID:{str(exc)}")
            declared_metrics_match = False
        if oos_outcome_metrics is not None:
            for key in ("net_expectancy_bps", "profit_factor", "win_rate", "coverage", "drawdown"):
                if key in metrics_raw:
                    try:
                        declared = float(metrics_raw[key])
                        computed = float(oos_outcome_metrics[key])
                        if not isfinite(declared) or abs(declared - computed) > 1e-6:
                            reasons.append(f"DECLARED_METRIC_DOES_NOT_MATCH_OUTCOME_LEDGER:{key}")
                            declared_metrics_match = False
                    except (TypeError, ValueError, OverflowError):
                        reasons.append(f"DECLARED_METRIC_INVALID:{key}")
                        declared_metrics_match = False
                metrics[key] = float(oos_outcome_metrics[key])
            metrics["eligible_opportunities"] = float(oos_outcome_metrics["eligible_opportunities"])
            metrics["accepted_signals"] = float(oos_outcome_metrics["accepted_signals"])
            metrics["profit_factor_defined"] = float(bool(oos_outcome_metrics["profit_factor_defined"]))
            if not oos_outcome_metrics["profit_factor_defined"]:
                reasons.append("PROFIT_FACTOR_UNDEFINED_NO_LOSSES")
        if holdout_outcome_metrics is not None:
            for key in ("net_expectancy_bps", "profit_factor", "win_rate", "coverage", "drawdown"):
                metrics[f"holdout_{key}"] = float(holdout_outcome_metrics[key])
            metrics["holdout_eligible_opportunities"] = float(
                holdout_outcome_metrics["eligible_opportunities"])
            metrics["holdout_accepted_signals"] = float(
                holdout_outcome_metrics["accepted_signals"])
            if not holdout_outcome_metrics["profit_factor_defined"]:
                reasons.append("HOLDOUT_PROFIT_FACTOR_UNDEFINED_NO_LOSSES")

        if oos_outcome_metrics is not None:
            if metrics["net_expectancy_bps"] <= minimum_expectancy_bps:
                reasons.append("NET_EXPECTANCY_BELOW_THRESHOLD")
            if metrics["profit_factor"] < minimum_profit_factor:
                reasons.append("PROFIT_FACTOR_BELOW_THRESHOLD")

        gates["outcome_metrics_reconciled"] = (
            gates.get("outcome_metrics_reconciled", False)
            and oos_outcome_metrics is not None
            and holdout_outcome_metrics is not None
            and baseline_cost_valid and holdout_cost_valid
            and declared_metrics_match
        )
        if not gates["outcome_metrics_reconciled"]:
            reasons.append("OUTCOME_METRICS_NOT_RECONCILED")

        gates["economic_net_costs"] = (
            gates.get("economic_net_costs", False)
            and evidence.get("net_of_all_costs") is True
            and baseline_cost_valid and holdout_cost_valid
        )
        if not baseline_cost_valid:
            reasons.append("BASELINE_ITEMIZED_COST_RECONCILIATION_FAILED")
        if not holdout_cost_valid:
            reasons.append("HOLDOUT_ITEMIZED_COST_RECONCILIATION_FAILED")
        if baseline_cost_audit is not None:
            metrics["baseline_cost_ledger_pairs"] = float(baseline_cost_audit["pair_count"])
        if holdout_cost_audit is not None:
            metrics["holdout_cost_ledger_pairs"] = float(holdout_cost_audit["pair_count"])
        if holdout_report is not None:
            metrics["holdout_net_edge_bps"] = float(holdout_report["mean_paired_net_edge_bps"])
            metrics["holdout_ci_lower_bps"] = float(holdout_report["ci_lower_bps"])
            metrics["holdout_ci_upper_bps"] = float(holdout_report["ci_upper_bps"])
            metrics["holdout_p_value"] = float(holdout_report["empirical_two_sided_p_value"])
        status = (InventionStatus.VALIDATION_CANDIDATE if not reasons
                  else InventionStatus.NEEDS_MORE_DATA if "INSUFFICIENT_OOS_SAMPLE" in reasons
                  else InventionStatus.REJECTED)
        return EvaluationResult(invention.invention_id, status, gates, tuple(reasons),
                                metrics, n, True, False)


def run_invention_cycle(context: ResearchContext, evidence: Mapping[str, Any],
                        components: Sequence[Component], baseline_id: str,
                        preregistration_id: str) -> dict[str, Any]:
    """Run all three need detectors, compose candidates, and return audit-ready research."""
    detectors: tuple[NeedDetector, ...] = (ScientificGapDetector(),
        PerformanceGapDetector(), MarketBehaviorGapDetector())
    needs = [need for detector in detectors for need in detector.detect(context, evidence)]
    inventions = InventionComposer().compose(needs, components, baseline_id,
                                              preregistration_id) if needs else []
    cycle_identity = {
        "context": asdict(context),
        "evidence": evidence,
        "components": [asdict(component) for component in components],
        "baseline_id": baseline_id,
        "preregistration_id": preregistration_id,
    }
    cycle_payload = json.dumps(cycle_identity, sort_keys=True, default=str, allow_nan=False)
    return {
        "cycle_id": sha256(cycle_payload.encode()).hexdigest()[:16],
        "evidence_hash": sha256(json.dumps(evidence, sort_keys=True, default=str,
                                             allow_nan=False).encode()).hexdigest(),
        "context": asdict(context),
        "detector_ids": [d.detector_id for d in detectors],
        "needs": [dict(asdict(n), need_id=n.need_id) for n in needs],
        "inventions": [asdict(i) for i in inventions],
        "needs_count": len(needs),
        "candidate_inventions_count": len(inventions),
        "status": "SHADOW_RESEARCH_ONLY",
        "production_promotion_enabled": False,
        "signal_delivery_enabled": False,
        "trade_execution_enabled": False,
    }
