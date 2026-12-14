"""Evidence-safe contracts for the eight independent ELIA 98 engines.

Historical engine names and METHOD-to-engine assignments are deliberately not
invented here. Until source evidence resolves those identities and mappings,
all eight slots remain independent, disabled, and WAIT-only.
"""
from __future__ import annotations

from typing import Any
import math
import uuid

ENGINE_IDS = tuple(f"ENGINE-{index:02d}" for index in range(1, 9))
SYMBOLS = ("EURUSD", "GBPUSD")
HORIZONS = ("SCALP", "SWING", "MULTI_DAY")
VALID_SIDES = {"BUY", "SELL", "WAIT"}


def engine_registry() -> list[dict[str, Any]]:
    return [
        {
            "engine_id": engine_id,
            "independent": True,
            "enabled": False,
            "implementation_status": "NOT_IMPLEMENTED",
            "name": f"{engine_id} — historical identity unresolved",
            "identity_status": "UNRESOLVED",
            "method_mapping_status": "UNRESOLVED",
            "method_ids": [],
            "reason_code": "ENGINE_IDENTITY_AND_METHOD_MAPPING_UNRESOLVED",
        }
        for engine_id in ENGINE_IDS
    ]


def build_engine_outputs(*, data_valid: bool, snapshot_id: str | None,
                         created_at_ms: int) -> list[dict[str, Any]]:
    outputs = []
    run_id = uuid.uuid4().hex
    for symbol in SYMBOLS:
        for horizon in HORIZONS:
            for engine_id in ENGINE_IDS:
                reason_code = ("ENGINE_SPEC_UNRESOLVED" if data_valid
                               else "MARKET_DATA_NOT_VALIDATED")
                outputs.append({
                    "run_id": run_id,
                    "engine_id": engine_id,
                    "engine_version": "0.0.0",
                    "independent": True,
                    "symbol": symbol,
                    "horizon": horizon,
                    "side": "WAIT",
                    "status": "WAIT",
                    "evaluated": False,
                    "confidence": None,
                    "entry": None,
                    "stop_loss": None,
                    "take_profits": [],
                    "method_ids": [],
                    "method_mapping_status": "UNRESOLVED",
                    "identity_status": "UNRESOLVED",
                    "implementation_status": "NOT_IMPLEMENTED",
                    "reason_code": reason_code,
                    "reason": ("هویت تاریخی و نگاشت روش‌های این موتور هنوز با سند معتبر تعیین نشده است."
                               if data_valid else
                               "داده بازار معتبر و تازه برای ارزیابی موتور تأیید نشده است."),
                    "warnings": [reason_code],
                    "snapshot_id": snapshot_id,
                    "created_at_ms": created_at_ms,
                    "valid_until_ms": None,
                    "execution_enabled": False,
                })
    return outputs


def build_decisions(*, engine_outputs: list[dict[str, Any]],
                    data_valid: bool) -> list[dict[str, Any]]:
    decisions = []
    for symbol in SYMBOLS:
        for horizon in HORIZONS:
            slots = [item for item in engine_outputs
                     if item.get("symbol") == symbol and item.get("horizon") == horizon]
            decisions.append({
                "symbol": symbol,
                "horizon": horizon,
                "side": "WAIT",
                "status": "WAIT",
                "eligible": False,
                "candidate_count": 0,
                "engine_count": len(slots),
                "aggregation_policy_status": "UNRESOLVED",
                "reason_code": ("ENGINE_MAPPING_OR_AGGREGATION_UNRESOLVED"
                                if data_valid else "MARKET_DATA_NOT_VALIDATED"),
                "reason": ("تا تعیین مستند هویت/نگاشت هشت موتور و سیاست تجمیع، تصمیم BUY/SELL مجاز نیست."
                           if data_valid else
                           "داده بازار معتبر نیست؛ تصمیم در وضعیت WAIT باقی می‌ماند."),
                "entry": None,
                "stop_loss": None,
                "take_profits": [],
                "confidence": None,
                "execution_enabled": False,
            })
    return decisions


def validate_candidate(candidate: dict[str, Any]) -> tuple[bool, str]:
    """Fail-closed contract for future engine candidates; no strategy is implemented."""
    if not isinstance(candidate, dict) or candidate.get("engine_id") not in ENGINE_IDS:
        return False, "UNKNOWN_ENGINE"
    if candidate.get("symbol") not in SYMBOLS or candidate.get("horizon") not in HORIZONS:
        return False, "INVALID_SYMBOL_OR_HORIZON"
    if candidate.get("side") not in VALID_SIDES:
        return False, "INVALID_SIDE"
    if candidate.get("side") == "WAIT":
        if any(candidate.get(key) is not None for key in ("entry", "stop_loss")):
            return False, "WAIT_MUST_NOT_HAVE_ENTRY_OR_STOP"
        if candidate.get("take_profits") not in (None, []):
            return False, "WAIT_MUST_NOT_HAVE_TARGETS"
        return True, "WAIT"
    if candidate.get("implementation_status") != "IMPLEMENTED":
        return False, "ENGINE_NOT_IMPLEMENTED"
    if candidate.get("identity_status") != "VERIFIED":
        return False, "ENGINE_IDENTITY_NOT_VERIFIED"
    if candidate.get("method_mapping_status") != "VERIFIED":
        return False, "METHOD_MAPPING_NOT_VERIFIED"
    methods = candidate.get("method_ids")
    if not isinstance(methods, list) or not methods:
        return False, "METHOD_PROVENANCE_REQUIRED"
    if not candidate.get("snapshot_id"):
        return False, "SNAPSHOT_PROVENANCE_REQUIRED"
    try:
        confidence = float(candidate.get("confidence"))
        entry = float(candidate.get("entry"))
        stop = float(candidate.get("stop_loss"))
        targets = [float(value) for value in candidate.get("take_profits", [])]
    except (TypeError, ValueError, OverflowError):
        return False, "INVALID_NUMERIC_FIELDS"
    if not math.isfinite(confidence) or not 0 <= confidence <= 1:
        return False, "CONFIDENCE_OUT_OF_RANGE"
    if not all(math.isfinite(value) and value > 0 for value in [entry, stop, *targets]):
        return False, "INVALID_PRICE_LEVEL"
    if len(targets) != 3:
        return False, "THREE_TARGETS_REQUIRED"
    if candidate["side"] == "BUY" and not stop < entry < targets[0] < targets[1] < targets[2]:
        return False, "BUY_PRICE_ORDER_INVALID"
    if candidate["side"] == "SELL" and not targets[2] < targets[1] < targets[0] < entry < stop:
        return False, "SELL_PRICE_ORDER_INVALID"
    return True, "CANDIDATE_VALID"
