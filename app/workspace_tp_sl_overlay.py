"""Widen-only TP/SL overlay for isolated ELIA Workspace Agent cards.

This module runs at the Workspace ingest boundary. It never creates or filters
candidates and never changes signal engines, direction, entry, identity or
publication decisions. Missing/invalid evidence leaves supplied levels intact.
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


def _first_number(*values: Any) -> float | None:
    for value in values:
        result = _number(value)
        if result is not None and result > 0:
            return result
    return None


def _round_away(value: float, direction: str, kind: str, decimals: int) -> float:
    # Decimal rounding must never move protection/targets toward entry.
    scale = 10 ** decimals
    scaled = value * scale
    if kind == "stop":
        rounded = math.floor(scaled + 1e-10) if direction == "BUY" else math.ceil(scaled - 1e-10)
    else:
        rounded = math.ceil(scaled - 1e-10) if direction == "BUY" else math.floor(scaled + 1e-10)
    return rounded / scale


def _widen_candidate(candidate: dict[str, Any], facts: dict[str, Any],
                     symbol: str, card_type: str) -> dict[str, Any]:
    direction = str(candidate.get("direction") or "").upper()
    pip = _PIP.get(symbol)
    if direction not in {"BUY", "SELL"} or pip is None:
        return candidate
    entry = _number(candidate.get("entry"))
    stop = _number(candidate.get("stop_loss"))
    raw_targets = candidate.get("take_profits")
    if entry is None or stop is None or entry <= 0 or stop <= 0 or not isinstance(raw_targets, list):
        return candidate
    targets = [_number(value) for value in raw_targets]
    if not targets or any(value is None or value <= 0 for value in targets[:3]):
        return candidate
    targets = [float(value) for value in targets[:3]]
    if direction == "BUY":
        if stop >= entry or any(value <= entry for value in targets) or targets != sorted(targets):
            return candidate
    else:
        if stop <= entry or any(value >= entry for value in targets) or targets != sorted(targets, reverse=True):
            return candidate
    atr = _first_number(candidate.get("atr14"), facts.get("atr14"), facts.get("atr"))
    if atr is None:
        return candidate

    decimals = 3 if symbol == "USDJPY" else 5
    original_stop_distance = abs(entry - stop)
    if original_stop_distance <= 0:
        return candidate

    # Use a confirmed support/resistance zone only when it is on the protective side.
    pivot = None
    if direction == "BUY":
        pivot = _first_number(
            facts.get("recent_support_zone_low"), candidate.get("pivot_low"),
            facts.get("recent_swing_low"), facts.get("support_low"),
        )
        pivot_stop = pivot - max(0.25 * atr, 1.5 * pip) if pivot is not None and pivot < entry else None
        desired_stop_distance = max(original_stop_distance, entry - pivot_stop) if pivot_stop is not None else max(original_stop_distance, 1.25 * atr, 1.5 * pip)
    else:
        pivot = _first_number(
            facts.get("recent_resistance_zone_high"), candidate.get("pivot_high"),
            facts.get("recent_swing_high"), facts.get("resistance_high"),
        )
        pivot_stop = pivot + max(0.25 * atr, 1.5 * pip) if pivot is not None and pivot > entry else None
        desired_stop_distance = max(original_stop_distance, pivot_stop - entry) if pivot_stop is not None else max(original_stop_distance, 1.25 * atr, 1.5 * pip)

    cost_pips = _number(candidate.get("total_cost_pips"))
    if cost_pips is None:
        cost_pips = _number(facts.get("total_cost_pips"))
    cost_distance = max(0.0, cost_pips or 0.0) * pip

    new_stop = entry - desired_stop_distance if direction == "BUY" else entry + desired_stop_distance
    new_stop = _round_away(new_stop, direction, "stop", decimals)
    new_targets = []
    for index, original_target in enumerate(targets):
        original_distance = abs(original_target - entry)
        rr_distance = desired_stop_distance * _R_MULTIPLES[min(index, len(_R_MULTIPLES) - 1)] + cost_distance
        distance = max(original_distance, rr_distance)
        raw_target = entry + distance if direction == "BUY" else entry - distance
        rounded = _round_away(raw_target, direction, "target", decimals)
        # Explicit postcondition: never tighten any pre-existing level.
        if direction == "BUY":
            rounded = min(new_stop, rounded) if rounded <= entry else max(rounded, original_target)
        else:
            rounded = max(new_stop, rounded) if rounded >= entry else min(rounded, original_target)
        new_targets.append(rounded)

    if direction == "BUY":
        new_stop = min(new_stop, stop)
        new_targets = [max(value, original) for value, original in zip(new_targets, targets)]
    else:
        new_stop = max(new_stop, stop)
        new_targets = [min(value, original) for value, original in zip(new_targets, targets)]

    changed = new_stop != stop or new_targets != targets
    if changed:
        candidate["stop_loss"] = new_stop
        candidate["take_profits"] = new_targets
        candidate["tp_sl_adjustment"] = {
            "applied": True,
            "scope": "WORKSPACE_AGENT_ONLY",
            "method": "ATR14_CONFIRMED_PIVOT_RR_WIDEN_ONLY",
            "atr14": atr,
            "original_stop_loss": stop,
            "original_take_profits": targets,
            "final_stop_loss": new_stop,
            "final_take_profits": new_targets,
            "risk_distance": abs(entry - new_stop),
            "cost_hurdle_pips": max(0.0, cost_pips or 0.0),
            "engines_changed": False,
            "entry_filters_changed": False,
            "execution_enabled": False,
        }
    return candidate


def apply_workspace_tp_sl_overlay(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copied Workspace payload with only candidate TP/SL levels widened."""
    if not isinstance(payload, dict):
        raise ValueError("Workspace payload must be an object.")
    result = copy.deepcopy(payload)
    cards = result.get("cards")
    if not isinstance(cards, list):
        return result
    for card in cards:
        if not isinstance(card, dict):
            continue
        symbol = str(card.get("symbol") or "").upper().replace("/", "")
        facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
        candidate = facts.get("candidate")
        if isinstance(candidate, dict):
            _widen_candidate(candidate, facts, symbol, str(card.get("card_type") or "").upper())
    return result
