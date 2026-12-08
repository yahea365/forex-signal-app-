"""ELIA Indicator V1: research-only multi-horizon decision orchestrator.

Combines regime, pre-move activity, liquidity sweep and confirmed S-B-T structure.
It emits heuristic states/scores only; no calibrated probabilities or live orders.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.forecast_features_v1 import ensemble_forecast, liquidity_sweep
from app.market_path_v3 import assess_market_path
from app.pre_move_watch_v1 import pre_move_watch
from app.sweep_break_trigger_v1 import sweep_break_trigger


def _safe_path(bars: Sequence[Any], spread: float | None) -> dict:
    return assess_market_path(bars, spread_price=spread)


def _safe_watch(bars: Sequence[Any], spread: float | None) -> dict:
    return pre_move_watch(bars, spread_price=spread)


def _safe_sbt(bars: Sequence[Any]) -> dict:
    return sweep_break_trigger(bars)


def _status(bias: str, sbt: dict, sweep: dict, watch: dict, path: dict) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if path.get("cost_gate") == "HIGH_COST" or watch.get("state") == "WAIT_COST":
        return "ELIA_WAIT", ["COST_GATE_BLOCK"]
    if path.get("regime") == "UNKNOWN":
        return "ELIA_WAIT", ["INSUFFICIENT_OR_INVALID_DATA"]
    confirmed = sbt.get("bias")
    if confirmed in ("BUY", "SELL"):
        reasons.append("SWEEP_BREAK_TRIGGER_CONFIRMED")
        if confirmed != bias and bias in ("BUY", "SELL"):
            return "ELIA_REVERSAL", reasons + ["STRUCTURE_OPPOSES_LOCAL_REGIME"]
        return ("ELIA_BUY" if confirmed == "BUY" else "ELIA_SELL"), reasons
    if sweep.get("bias") in ("BUY", "SELL"):
        reasons.append("SWEEP_RECLAIM_ONLY_NOT_ENTRY")
    if watch.get("state") == "WATCH":
        reasons.append("PRE_MOVE_CONDITIONS_DETECTED")
        return "ELIA_EARLY", reasons
    if path.get("bias") == "WAIT":
        return "ELIA_WAIT", reasons + ["NO_CLEAR_REGIME_OR_TRIGGER"]
    return "ELIA_WAIT", reasons + ["REGIME_WITHOUT_CONFIRMED_ENTRY_TRIGGER"]


def _evaluate(name: str, bars: Sequence[Any] | None, spread: float | None) -> dict:
    if not bars:
        return {"horizon": name, "status": "ELIA_WAIT", "bias": "WAIT",
                "score": 0.0, "reasons": ["MISSING_TIMEFRAME_DATA"]}
    path = _safe_path(bars, spread)
    watch = _safe_watch(bars, spread)
    sweep = liquidity_sweep(bars)
    sbt = _safe_sbt(bars)
    bias = path.get("bias", "WAIT")
    status, reasons = _status(bias, sbt, sweep, watch, path)
    # This score is a transparent evidence-strength descriptor, not a probability.
    score = 0.0
    if path.get("regime", "").startswith("TRENDING"):
        score += 0.35 * float(path.get("score", 0.0))
    if sbt.get("bias") in ("BUY", "SELL"):
        score += 0.50
    if sweep.get("bias") in ("BUY", "SELL"):
        score += 0.15 * float(sweep.get("score", 0.0))
    if watch.get("state") == "WATCH":
        score = max(score, 0.35 * float(watch.get("readiness_score", 0.0)))
    if status in ("ELIA_WAIT", "ELIA_EARLY"):
        score = min(score, 0.49)
    return {
        "horizon": name, "status": status,
        "bias": sbt.get("bias") if status in ("ELIA_BUY", "ELIA_SELL", "ELIA_REVERSAL") else (
            watch.get("tilt", "NEUTRAL") if status == "ELIA_EARLY" else "WAIT"),
        "score": round(min(1.0, score), 3),
        "regime": path.get("regime"), "activity": path.get("activity"),
        "cost_gate": path.get("cost_gate"),
        "pre_move": watch.get("state"), "sweep": sweep.get("state"),
        "structure": sbt.get("state"), "reasons": reasons,
        "probability_claim": False,
    }


def elia_indicator(
    timeframes: Mapping[str, Sequence[Any]],
    *,
    spreads: Mapping[str, float] | None = None,
) -> dict:
    """Evaluate scalp, swing and multi-day views independently.

    Required keys: M5/M15 for scalp, H1/H4 for swing, H4/D1 for multi-day.
    A missing timeframe is WAIT. Scalp is intentionally not vetoed by H4/D1.
    """
    spreads = spreads or {}
    scalp_bars = timeframes.get("M15") or timeframes.get("M5")
    swing_bars = timeframes.get("H1")
    multi_h4, multi_d1 = timeframes.get("H4"), timeframes.get("D1")

    scalp = _evaluate("SCALP_5_60M", scalp_bars, spreads.get("M15", spreads.get("M5")))
    swing = _evaluate("SWING_4H_2D", swing_bars, spreads.get("H1"))
    multi = {"horizon": "MULTIDAY_2_5D", "status": "ELIA_WAIT", "bias": "WAIT",
             "score": 0.0, "reasons": ["MISSING_H4_OR_D1"], "probability_claim": False}
    if multi_h4 and multi_d1:
        forecast = ensemble_forecast(timeframes.get("H1", ()), multi_h4, multi_d1)
        h4_eval = _evaluate("MULTIDAY_H4", multi_h4, spreads.get("H4"))
        d1_eval = _evaluate("MULTIDAY_D1", multi_d1, spreads.get("D1"))
        bias = "BUY" if forecast.get("bias") == 1 else "SELL" if forecast.get("bias") == -1 else "WAIT"
        if h4_eval["status"] in ("ELIA_WAIT", "ELIA_EARLY") or d1_eval["status"] in ("ELIA_WAIT", "ELIA_EARLY"):
            bias = "WAIT"
        multi = {
            "horizon": "MULTIDAY_2_5D",
            "status": "ELIA_BUY" if bias == "BUY" else "ELIA_SELL" if bias == "SELL" else "ELIA_WAIT",
            "bias": bias, "score": round(float(forecast.get("strength", 0.0)) * float(forecast.get("coverage", 0.0)), 3),
            "consensus": forecast.get("label"), "coverage": forecast.get("coverage"),
            "h4_status": h4_eval["status"], "d1_status": d1_eval["status"],
            "reasons": ["H4_D1_WEIGHTED_CONSENSUS"] if bias != "WAIT" else ["NO_STRICT_H4_D1_CONSENSUS"],
            "probability_claim": False,
        }
    return {
        "indicator": "ELIA_V1_RESEARCH",
        "scalp": scalp, "swing": swing, "multi_day": multi,
        "safety": {"closed_bars_only": True, "probabilities_calibrated": False,
                   "live_engine_connected": False, "trade_execution": False},
    }
