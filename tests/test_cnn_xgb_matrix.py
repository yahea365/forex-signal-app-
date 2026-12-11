from __future__ import annotations

from app.quant_lab.cnn_xgb_matrix import cnn_xgb_matrix


def test_both_models_valid_continue_research_only():
    result = cnn_xgb_matrix("READY", "READY")
    assert result["continue_risk_evaluation"] is True
    assert result["action"] == "CONTINUE_RESEARCH_RISK_EVALUATION"
    assert result["trade_vote"] is False
    assert result["execution_enabled"] is False


def test_one_missing_model_does_not_veto_baseline_signal():
    result = cnn_xgb_matrix("READY", "ARTIFACTS_UNAVAILABLE")
    assert result["state"] == "PARTIAL"
    assert result["continue_risk_evaluation"] is False
    assert result["trade_vote"] is False
    assert result["execution_enabled"] is False
