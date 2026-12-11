"""Decision annotations. Research-model absence never vetoes baseline signals."""
from __future__ import annotations
from typing import Any

HARD_DATA_REASONS = {"INVALID_DIRECTION","INVALID_ENTRY","INVALID_PRICE_DATA","INVALID_STOP","INVALID_TARGETS"}

def evaluate_candidate(signal: dict[str, Any], *, symbol: str, cycle: str,
                       candle_count: int | None = None, min_candles: int = 200,
                       artifact_state: str = "ARTIFACTS_UNAVAILABLE") -> dict[str, Any]:
    direction = str(signal.get("direction") or "").upper()
    reasons: list[str] = []
    if direction not in {"BUY","SELL"}: reasons.append("INVALID_DIRECTION")
    try:
        entry = float(signal.get("entry"))
        if not (entry > 0 and entry < float("inf")): reasons.append("INVALID_ENTRY")
    except (TypeError,ValueError,OverflowError):
        reasons.append("INVALID_ENTRY")
    if candle_count is not None and candle_count < min_candles:
        reasons.append("INSUFFICIENT_CANDLES")
    # Model artifacts are observers only. Missing AI weights are recorded but
    # deliberately excluded from hard_block_reasons and never erase a setup.
    research_note = None if artifact_state == "READY" else "RESEARCH_MODELS_NOT_READY"
    hard = [x for x in reasons if x in HARD_DATA_REASONS]
    return {"symbol":symbol,"cycle":cycle,"direction":direction,
            "decision":"BLOCKED" if hard else "CANDIDATE_RETAINED" if not reasons else "WAIT",
            "reason_codes":reasons,"hard_block_reasons":hard,
            "research_model_note":research_note,"research_models_can_veto":False,
            "execution_enabled":False}
