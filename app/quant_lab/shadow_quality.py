"""Shadow-only signal quality diagnostics for ELIA QUANT.

This module annotates baseline signals without filtering, re-ranking, changing
prices, or modifying the signal list. Scores are heuristic diagnostics, not
win probabilities. No trained meta-label model is assumed to exist.
"""
from __future__ import annotations
from typing import Any

MODEL_VERSION = "elia-shadow-quality-v0.3"


def _side(value: Any) -> str:
    side = str(value or "").upper()
    return side if side in ("BUY", "SELL") else ""


def evaluate_shadow_quality(analysis: dict[str, Any],
                            snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return per-signal shadow annotations while preserving baseline output."""
    symbols = analysis.get("symbols") or {}
    result: dict[str, Any] = {}
    for symbol, item in symbols.items():
        signals = item.get("signals") or []
        directions = [_side(s.get("direction")) for s in signals if isinstance(s, dict)]
        valid = [s for s in directions if s]
        buy, sell = valid.count("BUY"), valid.count("SELL")
        agreement = max(buy, sell) / len(valid) if valid else None
        regime = str(((item.get("predictive_brain") or {}).get("regime") or
                      (snapshot.get("regime") or {}).get(symbol) or {}).get("state", "UNKNOWN")).upper()
        annotations = []
        for index, sig in enumerate(signals):
            if not isinstance(sig, dict):
                continue
            side = _side(sig.get("direction"))
            score = sig.get("score")
            try:
                base = max(0.0, min(100.0, float(score))) if score is not None else 50.0
            except (TypeError, ValueError, OverflowError):
                base = 50.0
            # A bounded, transparent heuristic; no trained model and no gating.
            consensus = 50.0 if agreement is None or not side else (
                50.0 + 25.0 * (1 if (buy > sell and side == "BUY") or
                                (sell > buy and side == "SELL") else
                                -1 if (buy > sell and side == "SELL") or
                                (sell > buy and side == "BUY") else 0))
            annotations.append({
                "signal_index": index,
                "engine": str(sig.get("engine") or sig.get("cycle") or "UNKNOWN"),
                "direction": side or "UNKNOWN",
                "diagnostic_score": round(0.7 * base + 0.3 * consensus, 2),
                "baseline_score": base,
                "engine_direction_agreement": round(agreement, 4) if agreement is not None else None,
                "regime": regime,
                "label": "SHADOW_ONLY_HEURISTIC",
                "can_block_signal": False,
            })
        result[symbol] = {"baseline_signal_count": len(signals),
                          "annotations": annotations,
                          "regime": regime}
    return {"state": "AVAILABLE", "model_version": MODEL_VERSION,
            "method": "transparent_heuristic_pending_trained_meta_label",
            "calibration": "NOT_CALIBRATED", "symbols": result,
            "baseline_preserved": True, "can_block_or_modify_signals": False,
            "execution_enabled": False}
