"""Widen-only TP/SL overlay for isolated ELIA Workspace Agent cards.

Runs only at the separately authenticated Workspace ingest boundary. It never
creates or filters candidates and never changes engines, direction, entry,
identity, or publication decisions. Missing evidence preserves supplied levels.
"""
from __future__ import annotations
import copy
import math
from typing import Any

_PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}
_R_MULTIPLES = (1.8, 2.6, 3.4)


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _positive(*values: Any) -> float | None:
    for value in values:
        number = _number(value)
        if number is not None and number > 0:
            return number
    return None


def _round_away(value: float, direction: str, kind: str, decimals: int) -> float:
    scale = 10 ** decimals
    scaled = value * scale
    if kind == "stop":
        rounded = math.floor(scaled + 1e-10) if direction == "BUY" else math.ceil(scaled - 1e-10)
    else:
        rounded = math.ceil(scaled - 1e-10) if direction == "BUY" else math.floor(scaled + 1e-10)
    return rounded / scale


def _widen_candidate(candidate: dict[str, Any], facts: dict[str, Any], symbol: str) -> None:
    direction = str(candidate.get("direction") or "").upper()
    pip = _PIP.get(symbol)
    if direction not in {"BUY", "SELL"} or pip is None:
        return
    entry, stop = _number(candidate.get("entry")), _number(candidate.get("stop_loss"))
    raw_targets = candidate.get("take_profits")
    if entry is None or stop is None or entry <= 0 or stop <= 0 or not isinstance(raw_targets, list) or not 1 <= len(raw_targets) <= 3:
        return
    targets = [_number(value) for value in raw_targets[:3]]
    if not targets or any(value is None or value <= 0 for value in targets):
        return
    targets = [float(value) for value in targets]
    if direction == "BUY":
        if stop >= entry or any(value <= entry for value in targets) or targets != sorted(targets):
            return
    else:
        if stop <= entry or any(value >= entry for value in targets) or targets != sorted(targets, reverse=True):
            return
    atr = _positive(candidate.get("atr14"), facts.get("atr14"), facts.get("atr"))
    if atr is None:
        return

    decimals = 3 if symbol == "USDJPY" else 5
    original_risk = abs(entry - stop)
    if direction == "BUY":
        pivot = _positive(facts.get("recent_support_zone_low"), candidate.get("pivot_low"),
                          facts.get("recent_swing_low"), facts.get("support_low"))
        pivot_stop = pivot - max(0.25 * atr, 1.5 * pip) if pivot is not None and pivot < entry else None
        risk = max(original_risk, entry - pivot_stop) if pivot_stop is not None else max(original_risk, 1.25 * atr, 1.5 * pip)
        raw_stop = entry - risk
    else:
        pivot = _positive(facts.get("recent_resistance_zone_high"), candidate.get("pivot_high"),
                          facts.get("recent_swing_high"), facts.get("resistance_high"))
        pivot_stop = pivot + max(0.25 * atr, 1.5 * pip) if pivot is not None and pivot > entry else None
        risk = max(original_risk, pivot_stop - entry) if pivot_stop is not None else max(original_risk, 1.25 * atr, 1.5 * pip)
        raw_stop = entry + risk

    cost_pips = _number(candidate.get("total_cost_pips"))
    if cost_pips is None:
        cost_pips = _number(facts.get("total_cost_pips"))
    cost_distance = max(0.0, cost_pips or 0.0) * pip
    new_stop = _round_away(raw_stop, direction, "stop", decimals)
    new_targets = []
    for index, original in enumerate(targets):
        distance = max(abs(original - entry), risk * _R_MULTIPLES[index] + cost_distance)
        raw_target = entry + distance if direction == "BUY" else entry - distance
        new_targets.append(_round_away(raw_target, direction, "target", decimals))

    if direction == "BUY":
        new_stop = min(new_stop, stop)
        new_targets = [max(value, original) for value, original in zip(new_targets, targets)]
    else:
        new_stop = max(new_stop, stop)
        new_targets = [min(value, original) for value, original in zip(new_targets, targets)]

    if new_stop != stop or new_targets != targets:
        candidate["stop_loss"] = new_stop
        candidate["take_profits"] = new_targets
        candidate["tp_sl_adjustment"] = {
            "applied": True, "scope": "WORKSPACE_AGENT_ONLY",
            "method": "ATR14_CONFIRMED_PIVOT_RR_WIDEN_ONLY", "atr14": atr,
            "original_stop_loss": stop, "original_take_profits": targets,
            "final_stop_loss": new_stop, "final_take_profits": new_targets,
            "risk_distance": abs(entry - new_stop),
            "cost_hurdle_pips": max(0.0, cost_pips or 0.0),
            "engines_changed": False, "entry_filters_changed": False,
            "execution_enabled": False,
        }


def apply_workspace_tp_sl_overlay(payload: dict[str, Any]) -> dict[str, Any]:
    """Copy the payload and widen only candidate levels in Workspace cards."""
    if not isinstance(payload, dict):
        raise ValueError("Workspace payload must be an object.")
    result = copy.deepcopy(payload)
    cards = result.get("cards")
    if not isinstance(cards, list):
        return result
    for card in cards:
        if not isinstance(card, dict):
            continue
        facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
        candidate = facts.get("candidate")
        if isinstance(candidate, dict):
            _widen_candidate(candidate, facts, str(card.get("symbol") or "").upper().replace("/", ""))
    return result
