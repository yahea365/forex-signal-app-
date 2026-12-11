"""Decision annotations. Research-model absence never vetoes baseline signals."""
from __future__ import annotations
import math
from typing import Any

HARD_DATA_REASONS = {"INVALID_DIRECTION","INVALID_ENTRY","INVALID_PRICE_DATA","INVALID_STOP","INVALID_TARGETS"}

def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None

def evaluate_candidate(signal: dict[str, Any], *, symbol: str, cycle: str,
                       candle_count: int | None = None, min_candles: int = 200,
                       artifact_state: str = "ARTIFACTS_UNAVAILABLE") -> dict[str, Any]:
    direction = str(signal.get("direction") or "").upper()
    reasons: list[str] = []
    if direction not in {"BUY","SELL"}:
        reasons.append("INVALID_DIRECTION")
    entry = _number(signal.get("entry"))
    if entry is None or entry <= 0:
        reasons.append("INVALID_ENTRY")
    stop = _number(signal.get("stop_loss"))
    if stop is None:
        reasons.append("MISSING_STOP")
    elif entry is not None and ((direction == "BUY" and stop >= entry) or (direction == "SELL" and stop <= entry) or stop <= 0):
        reasons.append("INVALID_STOP")
    targets = signal.get("take_profits")
    if targets in (None, []):
        reasons.append("MISSING_TARGETS")
    elif not isinstance(targets, list):
        reasons.append("INVALID_TARGETS")
    else:
        parsed = [_number(value) for value in targets]
        if any(value is None for value in parsed):
            reasons.append("INVALID_TARGETS")
        elif entry is not None and direction == "BUY" and (any(value <= entry for value in parsed) or parsed != sorted(parsed)):
            reasons.append("INVALID_TARGETS")
        elif entry is not None and direction == "SELL" and (any(value >= entry for value in parsed) or parsed != sorted(parsed, reverse=True)):
            reasons.append("INVALID_TARGETS")
    if candle_count is not None and candle_count < min_candles:
        reasons.append("INSUFFICIENT_CANDLES")
    # Model artifacts are observers only. Missing AI weights are recorded but
    # deliberately excluded from hard_block_reasons and never erase a setup.
    research_note = None if artifact_state == "READY" else "RESEARCH_MODELS_NOT_READY"
    hard = [reason for reason in reasons if reason in HARD_DATA_REASONS]
    decision = "BLOCKED" if hard else "WAIT" if "INSUFFICIENT_CANDLES" in reasons else "CANDIDATE_RETAINED"
    return {"symbol":symbol,"cycle":cycle,"direction":direction,
            "decision":decision,"reason_codes":reasons,"hard_block_reasons":hard,
            "research_model_note":research_note,"research_models_can_veto":False,
            "execution_enabled":False}
