"""ELIA Indicator V2: separated forecast/context/entry layers (research only).

V2 fixes two architectural issues in V1:
- Multi-day direction is a forecast, not an H4/D1 entry trigger; it does not
  require short-horizon Sweep-Break-Trigger confirmation on both timeframes.
- Swing uses H1 as execution timeframe with H4/D1 as context, rather than H1
  in isolation. Context disagreement is reported, not silently conflated.

All scores are heuristic, not calibrated probabilities. No live integration.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.forecast_features_v1 import ensemble_forecast, horizon_bias, liquidity_sweep
from app.market_path_v3 import assess_market_path
from app.pre_move_watch_v1 import pre_move_watch
from app.sweep_break_trigger_v1 import sweep_break_trigger
from app.scenario_forecast_v1 import scenario_forecast


def _evaluate_entry(horizon: str, bars: Sequence[Any] | None,
                    spread: float | None) -> dict:
    if not bars:
        return {"horizon": horizon, "status": "ELIA_WAIT", "bias": "WAIT",
                "score": 0.0, "reasons": ["MISSING_TIMEFRAME_DATA"],
                "probability_claim": False}
    path = assess_market_path(bars, spread_price=spread)
    watch = pre_move_watch(bars, spread_price=spread)
    sweep = liquidity_sweep(bars)
    trigger = sweep_break_trigger(bars)
    reasons = []
    if path.get("cost_gate") == "HIGH_COST" or watch.get("state") == "WAIT_COST":
        return {"horizon": horizon, "status": "ELIA_WAIT", "bias": "WAIT",
                "score": 0.0, "regime": path.get("regime"),
                "reasons": ["COST_GATE_BLOCK"], "probability_claim": False}
    if path.get("regime") == "UNKNOWN":
        return {"horizon": horizon, "status": "ELIA_WAIT", "bias": "WAIT",
                "score": 0.0, "reasons": ["INVALID_OR_INSUFFICIENT_DATA"],
                "probability_claim": False}
    confirmed = trigger.get("bias")
    regime_bias = path.get("bias", "WAIT")
    if confirmed in ("BUY", "SELL"):
        # A structure trigger in a range is not promoted to an entry. It remains
        # visible as an observed pattern for later research.
        if regime_bias == "WAIT":
            status, bias = "ELIA_WAIT", "WAIT"
            reasons.append("STRUCTURE_TRIGGER_WITHOUT_CLEAR_REGIME")
        elif confirmed != regime_bias:
            status, bias = "ELIA_REVERSAL", confirmed
            reasons.append("CONFIRMED_STRUCTURE_OPPOSES_REGIME")
        else:
            status, bias = ("ELIA_BUY" if confirmed == "BUY" else "ELIA_SELL"), confirmed
            reasons.append("REGIME_AND_SBT_ALIGNED")
    elif watch.get("state") == "WATCH":
        status, bias = "ELIA_EARLY", watch.get("tilt", "NEUTRAL")
        reasons.append("PRE_MOVE_WATCH_NOT_ENTRY")
        if bias not in ("UP", "DOWN"):
            bias = "NEUTRAL"
    else:
        status, bias = "ELIA_WAIT", "WAIT"
        reasons.append("NO_CONFIRMED_ENTRY_TRIGGER")
    score = 0.0
    if path.get("regime", "").startswith("TRENDING"):
        score += 0.35 * float(path.get("score", 0.0))
    if confirmed in ("BUY", "SELL"):
        score += 0.50
    if sweep.get("bias") in ("BUY", "SELL"):
        score += 0.15 * float(sweep.get("score", 0.0))
    if watch.get("state") == "WATCH":
        score = max(score, 0.35 * float(watch.get("readiness_score", 0.0)))
    if status in ("ELIA_WAIT", "ELIA_EARLY"):
        score = min(score, 0.49)
    return {"horizon": horizon, "status": status, "bias": bias,
            "score": round(min(1.0, score), 3),
            "regime": path.get("regime"), "activity": path.get("activity"),
            "cost_gate": path.get("cost_gate"), "pre_move": watch.get("state"),
            "sweep": sweep.get("state"), "structure": trigger.get("state"),
            "reasons": reasons, "probability_claim": False}


def _context(bars: Sequence[Any] | None) -> dict:
    if not bars:
        return {"label": "UNKNOWN", "direction": 0, "strength": 0.0}
    result = horizon_bias(bars)
    return {"label": result.get("label", "UNKNOWN"),
            "direction": result.get("direction", 0),
            "strength": result.get("strength", 0.0)}


def elia_indicator_v2(timeframes: Mapping[str, Sequence[Any]], *,
                      spreads: Mapping[str, float] | None = None) -> dict:
    """Return separate entry decisions and a non-entry multi-day forecast.

    Scalp: M15 preferred, M5 fallback. Swing: H1 trigger, H4/D1 context.
    Multi-day: H4/D1 directional consensus; does not demand SBT on H4 and D1.
    """
    spreads = spreads or {}
    scalp_bars = timeframes.get("M15") or timeframes.get("M5")
    swing_bars = timeframes.get("H1")
    h4, d1 = timeframes.get("H4"), timeframes.get("D1")

    scalp = _evaluate_entry("SCALP_5_60M", scalp_bars,
                            spreads.get("M15", spreads.get("M5")))
    if scalp_bars:
        scalp["scenarios"] = scenario_forecast(scalp_bars, direction=scalp.get("bias", "NEUTRAL"))
    swing = _evaluate_entry("SWING_H1_EXECUTION", swing_bars, spreads.get("H1"))
    if swing_bars:
        swing["scenarios"] = scenario_forecast(swing_bars, direction=swing.get("bias", "NEUTRAL"))
    h4_context, d1_context = _context(h4), _context(d1)
    contexts = [x["direction"] for x in (h4_context, d1_context) if x["direction"]]
    if swing["bias"] in ("BUY", "SELL"):
        swing_dir = 1 if swing["bias"] == "BUY" else -1
        swing["higher_timeframe_context"] = {
            "H4": h4_context, "D1": d1_context,
            "aligned": bool(contexts) and all(x == swing_dir for x in contexts),
            "opposed": any(x == -swing_dir for x in contexts),
        }
        if swing["status"] in ("ELIA_BUY", "ELIA_SELL") and any(x == -swing_dir for x in contexts):
            swing["status"] = "ELIA_EARLY"
            swing["reasons"].append("H4_OR_D1_OPPOSES_H1; ENTRY_DOWNGRADED")
    else:
        swing["higher_timeframe_context"] = {"H4": h4_context, "D1": d1_context}

    multi = {"horizon": "MULTIDAY_2_5D", "status": "ELIA_WAIT",
             "bias": "WAIT", "score": 0.0, "reasons": ["MISSING_H4_OR_D1"],
             "probability_claim": False, "is_entry_signal": False}
    if h4 and d1:
        # H1 is optional supporting evidence; never a hard requirement for a
        # 2-5 day outlook. Missing H1 simply lowers ensemble coverage.
        forecast = ensemble_forecast(timeframes.get("H1", ()), h4, d1)
        bias = "BUY" if forecast.get("bias") == 1 else "SELL" if forecast.get("bias") == -1 else "WAIT"
        multi = {
            "horizon": "MULTIDAY_2_5D",
            "status": "ELIA_FORECAST_UP" if bias == "BUY" else
                      "ELIA_FORECAST_DOWN" if bias == "SELL" else "ELIA_WAIT",
            "bias": bias,
            "score": round(float(forecast.get("strength", 0.0)) *
                           float(forecast.get("coverage", 0.0)), 3),
            "consensus": forecast.get("label"),
            "coverage": forecast.get("coverage"),
            "horizons": forecast.get("horizons"),
            "reasons": ["H4_D1_DIRECTIONAL_FORECAST_NOT_ENTRY"] if bias != "WAIT"
                       else ["INSUFFICIENT_OR_CONFLICTING_H4_D1_EVIDENCE"],
            "probability_claim": False, "is_entry_signal": False,
            "scenarios": scenario_forecast(h4, direction=bias),
        }
    return {
        "indicator": "ELIA_V2_RESEARCH",
        "scalp": scalp, "swing": swing, "multi_day": multi,
        "safety": {"closed_bars_only": True, "probabilities_calibrated": False,
                   "live_engine_connected": False, "trade_execution": False},
    }
