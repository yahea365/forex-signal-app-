"""CNN-BiLSTM x XGBoost research-state matrix. Never a signal vote or execution path."""
from __future__ import annotations

from typing import Any


def cnn_xgb_matrix(cnn_state: str | None, xgb_state: str | None) -> dict[str, Any]:
    valid_states = {"READY", "VALID", "INVALID", "ERROR", "NOT_TRAINED_OR_NOT_VALIDATED",
                    "ARTIFACTS_UNAVAILABLE", "INVALID_OUTPUT"}
    cnn = str(cnn_state or "OFF").upper()
    xgb = str(xgb_state or "OFF").upper()
    if cnn not in valid_states:
        cnn = "OFF"
    if xgb not in valid_states:
        xgb = "OFF"
    cnn_valid = cnn in ("READY", "VALID")
    xgb_valid = xgb in ("READY", "VALID")
    both = cnn_valid and xgb_valid
    return {
        "cnn_bilstm": cnn,
        "xgboost": xgb,
        "state": "BOTH_VALID" if both else "PARTIAL" if cnn_valid or xgb_valid else "UNAVAILABLE",
        "continue_risk_evaluation": both,
        "action": "CONTINUE_RESEARCH_RISK_EVALUATION" if both else "WAIT_FOR_MODEL_VALIDATION",
        "reason_code": "BOTH_VALID" if both else
                       "CNN_NOT_VALIDATED" if not cnn_valid else "XGBOOST_NOT_VALIDATED",
        "trade_vote": False,
        "execution_enabled": False,
        "note": "این ماتریس فقط وضعیت دو مدل پژوهشی را گزارش می‌کند؛ سیگنال پایه را ایجاد یا حذف نمی‌کند.",
    }
