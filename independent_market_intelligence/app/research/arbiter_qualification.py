"""Fail-closed central arbiter qualification audit. No live authorization is granted."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

FAMILIES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")


@dataclass(frozen=True)
class ArbiterAudit:
    qualified_for_shadow: bool
    qualified_for_operational_review: bool
    operational_authorized: bool
    failed_gates: tuple[str, ...]
    passed_gates: tuple[str, ...]
    status: str
    recommendations: tuple[str, ...]


def audit_central_arbiter(payload: Mapping[str, Any],
                          evidence: Mapping[str, Any]) -> ArbiterAudit:
    """Check output integrity and evidence completeness; always withhold live authorization."""
    failures: list[str] = []
    passed: list[str] = []
    decisions = payload.get("decisions")
    if not isinstance(decisions, list):
        failures.append("DECISIONS_NOT_LIST")
    else:
        passed.append("DECISION_SCHEMA")
        if not decisions:
            failures.append("NO_CANDIDATE_DECISIONS")
        seen = set()
        for item in decisions:
            if not isinstance(item, Mapping):
                failures.append("MALFORMED_DECISION")
                continue
            family = item.get("family")
            if family not in FAMILIES:
                failures.append("UNKNOWN_OR_MISSING_FAMILY")
            identity = (family, item.get("symbol"), item.get("snapshot_id"), item.get("candidate_id"))
            if not all(identity):
                failures.append("DECISION_PROVENANCE_INCOMPLETE")
            if identity in seen:
                failures.append("DUPLICATE_DECISION_IDENTITY")
            seen.add(identity)
    if evidence.get("snapshot_time_aligned") is True:
        passed.append("SNAPSHOT_TIME_ALIGNMENT")
    else:
        failures.append("SNAPSHOT_TIME_ALIGNMENT_UNVERIFIED")
    if evidence.get("no_future_data_leakage") is True:
        passed.append("NO_FUTURE_DATA_LEAKAGE")
    else:
        failures.append("FUTURE_DATA_LEAKAGE_NOT_EXCLUDED")
    if evidence.get("cost_model_complete") is True:
        passed.append("ECONOMIC_COSTS")
    else:
        failures.append("COST_MODEL_INCOMPLETE")
    if evidence.get("family_specific_oos_validation") is True:
        passed.append("FAMILY_SPECIFIC_OOS")
    else:
        failures.append("FAMILY_OOS_VALIDATION_MISSING")
    if evidence.get("calibration_and_uncertainty_reported") is True:
        passed.append("CALIBRATION_AND_UNCERTAINTY")
    else:
        failures.append("CALIBRATION_OR_UNCERTAINTY_MISSING")
    if evidence.get("drawdown_and_tail_risk_reported") is True:
        passed.append("DRAWDOWN_AND_TAIL_RISK")
    else:
        failures.append("TAIL_RISK_REPORT_MISSING")
    if evidence.get("independent_holdout") is True:
        passed.append("INDEPENDENT_HOLDOUT")
    else:
        failures.append("INDEPENDENT_HOLDOUT_MISSING")
    if evidence.get("multiple_testing_adjusted") is True:
        passed.append("MULTIPLE_TESTING_CONTROL")
    else:
        failures.append("MULTIPLE_TESTING_UNCONTROLLED")
    if evidence.get("human_review_approval") is True:
        passed.append("HUMAN_REVIEW")
    else:
        failures.append("HUMAN_REVIEW_NOT_GRANTED")
    shadow = not any(x in failures for x in (
        "DECISIONS_NOT_LIST", "MALFORMED_DECISION", "UNKNOWN_OR_MISSING_FAMILY",
        "DECISION_PROVENANCE_INCOMPLETE", "DUPLICATE_DECISION_IDENTITY"))
    operational_review = shadow and not failures
    return ArbiterAudit(
        qualified_for_shadow=shadow,
        qualified_for_operational_review=operational_review,
        operational_authorized=False,
        failed_gates=tuple(failures),
        passed_gates=tuple(passed),
        status="RESEARCH_SHADOW_ONLY" if not operational_review else "REQUIRES_SEPARATE_RELEASE_GOVERNANCE",
        recommendations=("Collect verified family-specific OOS evidence",
                         "Keep candidate supply and rejection diagnostics visible",
                         "Require independent release review and risk controls",
                         "This audit cannot enable live signals or trading"))


def arbiter_audit_dict(payload: Mapping[str, Any], evidence: Mapping[str, Any]) -> dict[str, Any]:
    audit = audit_central_arbiter(payload, evidence)
    return {**audit.__dict__, "operational_authorized": False,
            "signal_delivery_enabled": False, "trade_execution_enabled": False}
