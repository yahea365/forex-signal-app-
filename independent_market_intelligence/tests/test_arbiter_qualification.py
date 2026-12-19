from app.research.arbiter_qualification import audit_central_arbiter


def payload():
    return {"decisions": [{"family": "SCALP", "symbol": "EURUSD",
        "snapshot_id": "snap-1", "candidate_id": "cand-1"}]}


def complete_evidence():
    return {k: True for k in (
        "snapshot_time_aligned", "no_future_data_leakage", "cost_model_complete",
        "family_specific_oos_validation", "calibration_and_uncertainty_reported",
        "drawdown_and_tail_risk_reported", "independent_holdout",
        "multiple_testing_adjusted", "human_review_approval")}


def test_complete_evidence_only_qualifies_for_separate_review_not_live():
    result = audit_central_arbiter(payload(), complete_evidence())
    assert result.qualified_for_shadow
    assert result.qualified_for_operational_review
    assert result.operational_authorized is False
    assert result.status == "REQUIRES_SEPARATE_RELEASE_GOVERNANCE"


def test_missing_evidence_fails_closed():
    result = audit_central_arbiter(payload(), {})
    assert result.qualified_for_shadow
    assert result.qualified_for_operational_review is False
    assert result.operational_authorized is False
    assert "FAMILY_OOS_VALIDATION_MISSING" in result.failed_gates


def test_bad_provenance_disqualifies_shadow_decision():
    bad = {"decisions": [{"family": "UNKNOWN", "symbol": "", "snapshot_id": None,
                          "candidate_id": "cand"}]}
    result = audit_central_arbiter(bad, complete_evidence())
    assert result.qualified_for_shadow is False
    assert "UNKNOWN_OR_MISSING_FAMILY" in result.failed_gates
    assert "DECISION_PROVENANCE_INCOMPLETE" in result.failed_gates


def test_duplicate_decision_identity_is_rejected():
    p = payload()
    p["decisions"].append(dict(p["decisions"][0]))
    result = audit_central_arbiter(p, complete_evidence())
    assert result.qualified_for_shadow is False
    assert "DUPLICATE_DECISION_IDENTITY" in result.failed_gates
    assert result.operational_authorized is False
