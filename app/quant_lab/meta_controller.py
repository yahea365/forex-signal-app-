"""ELIA QUANT meta-controller and explicit veto gates.

This is an advisory signal-quality controller, not an order executor.
Only objective integrity failures and near-identical opposing theses are hard
vetoes. News, DXY, session, MTF and model uncertainty remain visible soft
warnings so that context does not create blanket signal blackouts.
"""
from __future__ import annotations

import math
from typing import Any

HARD_VETOES = {"INVALID_DIRECTION", "INVALID_ENTRY", "INVALID_STOP", "INVALID_TARGETS",
               "HIDDEN_SELF_HEDGE_WITHIN_SPREAD"}


def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _validate_candidate(signal: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return hard integrity failures separately from incomplete-data warnings."""
    hard: list[str] = []
    soft: list[str] = []
    direction = str(signal.get("direction") or "").upper()
    if direction not in ("BUY", "SELL"):
        return ["INVALID_DIRECTION"], []
    entry = _number(signal.get("entry"))
    stop = _number(signal.get("stop_loss"))
    targets = signal.get("take_profits")
    if entry is None or entry <= 0:
        hard.append("INVALID_ENTRY")
    if stop is None:
        soft.append("MISSING_STOP")
    elif stop <= 0 or entry is None or (direction == "BUY" and stop >= entry) or (direction == "SELL" and stop <= entry):
        hard.append("INVALID_STOP")
    if targets is None or targets == []:
        soft.append("MISSING_TARGETS")
    elif not isinstance(targets, list):
        hard.append("INVALID_TARGETS")
    else:
        parsed = [_number(x) for x in targets]
        if any(x is None for x in parsed):
            hard.append("INVALID_TARGETS")
        elif entry is not None and direction == "BUY":
            if any(x <= entry for x in parsed) or parsed != sorted(parsed):
                hard.append("INVALID_TARGETS")
        elif entry is not None and direction == "SELL":
            if any(x >= entry for x in parsed) or parsed != sorted(parsed, reverse=True):
                hard.append("INVALID_TARGETS")
    return hard, soft


def apply_meta_controller(symbols: dict[str, Any], snapshot: dict[str, Any],
                          generated_at_ms: int | None = None) -> dict[str, Any]:
    """Annotate, veto invalid/conflicting candidates, and retain every decision."""
    decisions: list[dict[str, Any]] = []
    accepted_by_symbol: dict[str, list[dict[str, Any]]] = {}
    summary = {"received": 0, "accepted": 0, "review": 0, "vetoed": 0}
    for symbol, item in symbols.items():
        if not isinstance(item, dict):
            continue
        rows = item.get("signals") or []
        prepared = []
        quote = ((snapshot.get("quotes") or {}).get(symbol) or {})
        bid, ask = _number(quote.get("bid")), _number(quote.get("ask"))
        spread = max(0.0, ask - bid) if bid is not None and ask is not None and ask >= bid else None
        pip_size = 0.01 if symbol.endswith("JPY") else 0.0001
        tolerance = max(spread or 0.0, 0.5 * pip_size)
        for index, signal in enumerate(rows):
            if not isinstance(signal, dict):
                continue
            summary["received"] += 1
            reasons, incomplete = _validate_candidate(signal)
            prepared.append({"symbol": symbol, "index": index, "signal": signal,
                             "reasons": reasons, "warnings": incomplete,
                             "decision": "VETOED" if reasons else "REVIEW" if incomplete else "ACCEPTED"})
        # Opposite candidates at effectively the same executable price are a
        # hidden self-hedge, not two independent opportunities. Veto both.
        for i, left in enumerate(prepared):
            if left["reasons"]:
                continue
            a = left["signal"]
            ea = _number(a.get("entry"))
            for right in prepared[i + 1:]:
                if right["reasons"]:
                    continue
                b = right["signal"]
                eb = _number(b.get("entry"))
                if (a.get("direction") != b.get("direction") and ea is not None
                        and eb is not None and abs(ea - eb) <= tolerance):
                    left["reasons"].append("HIDDEN_SELF_HEDGE_WITHIN_SPREAD")
                    right["reasons"].append("HIDDEN_SELF_HEDGE_WITHIN_SPREAD")
                    left["decision"] = right["decision"] = "VETOED"
        active = []
        for candidate in prepared:
            signal = candidate["signal"]
            warnings = list((signal.get("governance") or {}).get("warnings") or [])
            decision = candidate["decision"]
            if decision != "VETOED" and warnings:
                decision = "REVIEW"
            reason_codes = list(dict.fromkeys(candidate["reasons"] + candidate.get("warnings", []) + warnings))
            motor_id = str(signal.get("motor_id") or signal.get("source") or
                           signal.get("engine") or signal.get("cycle") or "CORE")
            record = {
                "symbol": symbol, "candidate_index": candidate["index"],
                "motor_id": motor_id, "cycle": signal.get("cycle") or signal.get("engine"),
                "direction": signal.get("direction"), "entry": signal.get("entry"),
                "stop_loss": signal.get("stop_loss"),
                "take_profits": signal.get("take_profits") or [],
                "decision": decision, "vetoed": decision == "VETOED",
                "reason_codes": reason_codes,
                "source": signal.get("source"), "model_version": signal.get("model_version"),
                "created_ms": generated_at_ms,
            }
            decisions.append(record)
            signal["meta_decision"] = {
                "state": decision, "vetoed": decision == "VETOED",
                "reason_codes": reason_codes, "motor_id": motor_id,
                "execution_enabled": False,
            }
            if decision == "VETOED":
                summary["vetoed"] += 1
            elif decision == "REVIEW":
                summary["review"] += 1
                active.append(signal)
            else:
                summary["accepted"] += 1
                active.append(signal)
        accepted_by_symbol[symbol] = active
        item["signals"] = active
    return {
        "version": "elia-meta-controller-v1",
        "mode": "ADVISORY_WITH_HARD_INTEGRITY_VETO",
        "summary": summary, "decisions": decisions,
        "hard_veto_codes": sorted(HARD_VETOES),
        "news_and_dxy_are_not_hard_vetoes": True,
        "execution_enabled": False,
    }
