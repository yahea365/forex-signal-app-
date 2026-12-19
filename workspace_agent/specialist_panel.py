"""Deterministic specialist panel for autonomous quantitative research.

This is a reproducible software panel (not a claim that external LLM agents or
supercomputers are running). Specialists independently inspect the same audit
snapshot, then a coordinator aggregates their research-only proposals.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

FAMILY_NAMES = ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")

SPECIALISTS = {
    "DATA_STEWARD": "data coverage, provenance, timestamps, missingness and label integrity",
    "QUANT_STATISTICIAN": "sample adequacy, uncertainty, baselines, calibration and multiple testing",
    "MICROSTRUCTURE_RESEARCHER": "price formation, event clustering, liquidity proxies and wave pressure",
    "SIGNAL_ENGINEER": "family-specific feature ablation, horizon fit and failure-mode diagnosis",
    "RISK_EXECUTION_REVIEWER": "spread, commission, slippage, swap, drawdown and realistic execution",
    "ADVERSARIAL_AUDITOR": "leakage, overfit, regime dependence, false claims and holdout contamination",
}


def _audit_family(audit: dict[str, Any], family: str) -> dict[str, Any]:
    reports = audit.get("family_reports") if isinstance(audit.get("family_reports"), dict) else {}
    row = reports.get(family) if isinstance(reports.get(family), dict) else {}
    return row


def _specialist_review(role: str, audit: dict[str, Any]) -> dict[str, Any]:
    findings = []
    per_family = {}
    for family in FAMILY_NAMES:
        row = _audit_family(audit, family)
        signals = int(row.get("signals_created") or 0)
        resolved = int(row.get("resolved_proxy_count") or 0)
        ambiguous = int(row.get("ambiguous_count") or 0)
        pending = int(row.get("unverified_or_pending_count") or 0)
        cost_status = str(row.get("cost_status") or "UNKNOWN")
        holdout_status = str(row.get("holdout_status") or "NOT_REPORTED")
        if role == "DATA_STEWARD":
            issue = "NO_SAMPLE" if signals == 0 else "OUTCOME_LABEL_AMBIGUITY" if ambiguous else "UNRESOLVED_OUTCOMES" if pending else "COVERAGE_REVIEW"
            action = "verify raw source, timestamp alignment and label completeness before modeling"
        elif role == "QUANT_STATISTICIAN":
            issue = "LOW_SAMPLE" if resolved < 100 else "UNCERTAINTY_AND_CALIBRATION"
            action = "report confidence intervals, compare naive baselines and correct for multiple tests"
        elif role == "MICROSTRUCTURE_RESEARCHER":
            issue = "NO_ORDER_FLOW_OR_CAUSAL_IDENTIFICATION"
            action = "test only price-derived pressure, event clustering and exhaustion proxies; label them as proxies"
        elif role == "SIGNAL_ENGINEER":
            issue = "NO_SAMPLE" if signals == 0 else "FAMILY_FEATURE_ABLATION"
            action = "generate a family-specific feature ablation and horizon-matched event study"
        elif role == "RISK_EXECUTION_REVIEWER":
            issue = "COST_MODEL_MISSING" if cost_status in {"UNKNOWN", "MISSING", "INCOMPLETE"} else "COST_SENSITIVITY"
            action = "stress net outcomes with spread, commission, slippage and swap; no live execution"
        else:
            issue = "HOLDOUT_NOT_VERIFIED" if holdout_status not in {"PASS", "VERIFIED_UNTOUCHED"} else "ADVERSARIAL_RETEST"
            action = "attempt leakage/overfit/regime-shift falsification and protect the untouched holdout"
        per_family[family] = {
            "issue": issue,
            "action": action,
            "observed_counts": {"signals": signals, "resolved": resolved, "ambiguous": ambiguous, "pending": pending},
            "cost_status": cost_status,
            "holdout_status": holdout_status,
        }
        findings.append({"family": family, **per_family[family]})
    return {"specialist_id": role, "expertise": SPECIALISTS[role], "findings": findings,
            "independent_review_completed": True, "research_only": True}


def run_specialist_panel(daily_audit: dict[str, Any], *, max_workers: int = 6) -> dict[str, Any]:
    """Run deterministic specialists in parallel and reconcile disagreements conservatively."""
    workers = max(1, min(int(max_workers), len(SPECIALISTS)))
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="research-specialist") as pool:
        futures = {role: pool.submit(_specialist_review, role, daily_audit) for role in SPECIALISTS}
        reviews = [futures[role].result() for role in SPECIALISTS]
    family_synthesis = {}
    for family in FAMILY_NAMES:
        notes = [review["findings"][FAMILY_NAMES.index(family)] for review in reviews]
        issues = sorted({item["issue"] for item in notes})
        actions = sorted({item["action"] for item in notes})
        # Evidence-first ordering: missing/uncertain data takes precedence over modeling.
        if any(issue in {"NO_SAMPLE", "OUTCOME_LABEL_AMBIGUITY", "UNRESOLVED_OUTCOMES"} for issue in issues):
            priority = "DATA_AND_LABEL_REPAIR_FIRST"
        elif "HOLDOUT_NOT_VERIFIED" in issues or "COST_MODEL_MISSING" in issues:
            priority = "VALIDATION_AND_COSTS_BEFORE_METHOD_SELECTION"
        else:
            priority = "FAMILY_SPECIFIC_ABLATION_AND_ROBUSTNESS"
        family_synthesis[family] = {
            "specialist_issue_votes": issues,
            "recommended_actions": actions,
            "priority": priority,
            "no_live_strategy_change": True,
        }
    return {
        "panel_id": "AUTONOMOUS_QUANT_RESEARCH_SPECIALIST_PANEL",
        "specialist_count": len(reviews),
        "specialists": reviews,
        "family_synthesis": family_synthesis,
        "execution_model": "DETERMINISTIC_PARALLEL_SOFTWARE_SPECIALISTS",
        "external_llm_agents_or_supercomputers_used": False,
        "research_only": True,
        "holdout_accessed": False,
        "live_strategy_change_allowed": False,
    }
