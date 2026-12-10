"""Composite multi-horizon predictive brain for ELIA QUANT.

Combines independent statistical and predictive-AI distributions with
transparent technical-core evidence. Outputs are research-only and uncalibrated.
No component can place or authorize a trade.
"""
from __future__ import annotations
import json, os, time
from pathlib import Path
from typing import Any

STAT_WEIGHT = 0.40
AI_WEIGHT = 0.40
TECH_WEIGHT = 0.20
MODEL_VERSION = "elia-composite-brain-v1.0"
HORIZONS = ("30m", "4h", "6h", "24h", "3d", "7d", "14d", "30d")
TECHNICAL_HORIZON_ENGINES = {
    "30m": {"SCALP", "REVERSAL"},
    "4h": {"SCALP", "SWING", "REVERSAL"},
    "6h": {"SWING", "REVERSAL"},
    "24h": {"SWING", "MULTI_DAY", "REVERSAL"},
    "3d": {"MULTI_DAY"},
    "7d": {"MULTI_DAY"},
    "14d": {"MULTI_DAY"},
    "30d": {"MULTI_DAY"},
}


def _distribution(payload: dict[str, Any], horizon: str, kind: str) -> dict[str, float] | None:
    h = (payload.get("horizons") or {}).get(horizon)
    if not isinstance(h, dict) or not h:
        return None
    if kind == "ai" and str(h.get("state", "")).upper() != "PREDICTION":
        return None
    if kind == "stat" and str(payload.get("state", "")).upper() not in ("FORECAST_AVAILABLE", "FORECAST"):
        return None
    try:
        if kind == "ai":
            vals = [float(h[k]) / 100.0 for k in
                    ("probability_down_pct", "probability_flat_pct", "probability_up_pct")]
        else:
            vals = [float(h[k]) / 100.0 for k in
                    ("model_probability_down_pct", "model_probability_flat_pct", "model_probability_up_pct")]
        if any(not (0.0 <= x <= 1.0) for x in vals):
            return None
        total = sum(vals)
        if total <= 0:
            return None
        return {"DOWN": vals[0]/total, "FLAT": vals[1]/total, "UP": vals[2]/total}
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def _technical_distribution(signals: list[dict[str, Any]]) -> tuple[dict[str, float] | None, dict[str, Any]]:
    # Count distinct technical engines once; repeated records from one engine
    # cannot inflate its influence.
    votes: dict[str, str] = {}
    for sig in signals:
        side = str(sig.get("direction", "")).upper()
        engine = str(sig.get("engine") or sig.get("cycle") or "UNKNOWN").upper()
        if side in ("BUY", "SELL") and engine not in votes:
            votes[engine] = side
    if not votes:
        return None, {"engines": [], "buy": 0, "sell": 0, "state": "NO_TECHNICAL_DIRECTION"}
    buy = sum(1 for x in votes.values() if x == "BUY")
    sell = sum(1 for x in votes.values() if x == "SELL")
    total = buy + sell
    dominant = max(buy, sell) / total
    # Technical evidence is a bounded directional tilt, not a probability of success.
    directional = 0.50 + 0.30 * (buy - sell) / total
    flat = 0.12
    remaining = 1.0 - flat
    up = remaining * directional
    down = remaining * (1.0 - directional)
    return {"DOWN": down, "FLAT": flat, "UP": up}, {
        "engines": sorted(votes), "buy": buy, "sell": sell,
        "state": "BUY_BIAS" if buy > sell else "SELL_BIAS" if sell > buy else "CONFLICT",
        "agreement_ratio": round(dominant, 4),
    }


def _blend(parts: list[tuple[str, dict[str, float], float]]) -> dict[str, float]:
    total_weight = sum(w for _, _, w in parts)
    return {k: sum(dist[k] * weight for _, dist, weight in parts) / total_weight
            for k in ("DOWN", "FLAT", "UP")}


def _smooth(current: dict[str, float], previous: dict[str, Any] | None,
            alpha: float, allow: bool) -> tuple[dict[str, float], bool]:
    if not allow or not isinstance(previous, dict):
        return current, False
    old = previous.get("distribution")
    stamp = previous.get("updated_at_ms")
    try:
        if not isinstance(old, dict) or int(time.time()*1000) - int(stamp) > 6*60*60*1000:
            return current, False
        oldv = {k: float(old[k]) for k in ("DOWN", "FLAT", "UP")}
        if any(v < 0 or v > 1 for v in oldv.values()) or sum(oldv.values()) <= 0:
            return current, False
        total = sum(oldv.values())
        oldv = {k: v/total for k, v in oldv.items()}
        mixed = {k: alpha*current[k] + (1-alpha)*oldv[k] for k in current}
        norm = sum(mixed.values())
        return {k: v/norm for k, v in mixed.items()}, True
    except (TypeError, ValueError, KeyError):
        return current, False


def _read_state(path: str) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_state(path: str, state: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def build_composite_brain(symbol: str, signals: list[dict[str, Any]],
                          statistical: dict[str, Any], ai: dict[str, Any],
                          context: dict[str, Any] | None = None,
                          state_path: str | None | bool = None) -> dict[str, Any]:
    context = context or {}
    configured = os.environ.get("ELIA_QUANT_BRAIN_STATE_PATH")
    if state_path is False:
        path = ""
    elif state_path:
        path = str(state_path)
    elif configured:
        path = configured
    elif Path("/data").is_dir() and os.access("/data", os.W_OK):
        path = "/data/elia_quant_brain_state.json"
    else:
        path = ""
    state = _read_state(path) if path else {}
    symbol_state = state.get(symbol, {}) if isinstance(state.get(symbol), dict) else {}
    technical, technical_meta = _technical_distribution(signals)
    technical_by_horizon: dict[str, dict[str, Any]] = {}
    output: dict[str, Any] = {}
    now = int(time.time()*1000)
    for horizon in HORIZONS:
        stat = _distribution(statistical, horizon, "stat")
        ai_dist = _distribution(ai, horizon, "ai")
        allowed_engines = TECHNICAL_HORIZON_ENGINES.get(horizon, set())
        horizon_signals = [
            sig for sig in signals
            if str(sig.get("engine") or sig.get("cycle") or "UNKNOWN").upper() in allowed_engines
        ]
        tech_dist, tech_meta = _technical_distribution(horizon_signals)
        technical_by_horizon[horizon] = tech_meta
        parts = []
        if stat is not None:
            parts.append(("statistical", stat, STAT_WEIGHT))
        if ai_dist is not None:
            parts.append(("predictive_ai", ai_dist, AI_WEIGHT))
        if tech_dist is not None:
            parts.append(("technical_cores", tech_dist, TECH_WEIGHT))
        if not parts:
            continue
        raw = _blend(parts)
        regime = str((statistical.get("regime") or {}).get("state") or "UNKNOWN").upper()
        stress = regime == "STRESS"
        # Sudden regime stress or a confirmed post-release reaction disables inertia.
        post_release = str((context.get("news_state") or {}).get("status", "")).lower() == "post_release_confirmed"
        alpha = 0.70 if stress or post_release else 0.30
        previous = symbol_state.get(horizon)
        smoothed, inertia = _smooth(raw, previous, alpha, not stress and not post_release)
        leader = max(smoothed, key=smoothed.get)
        ranked = sorted(smoothed.values(), reverse=True)
        margin = ranked[0] - ranked[1]
        direction = {"UP": "BUY", "DOWN": "SELL", "FLAT": "NEUTRAL"}[leader]
        output[horizon] = {
            "direction": direction,
            "distribution": {k: round(v, 4) for k, v in smoothed.items()},
            "raw_distribution": {k: round(v, 4) for k, v in raw.items()},
            "leading_class": leader,
            "margin": round(margin, 4),
            "model_sources": [name for name, _, _ in parts],
            "models_used": len(parts),
            "inertia_applied": inertia,
            "smoothing_alpha": alpha if inertia else 1.0,
            "regime": regime,
            "state": "RESEARCH_FORECAST" if margin >= 0.05 else "LOW_SEPARATION",
            "calibration": "UNCALIBRATED",
            "probability_semantics": "directional_model_distribution_not_trade_win_probability",
        }
        symbol_state[horizon] = {"distribution": smoothed, "updated_at_ms": now}
    if path:
        state[symbol] = symbol_state
        _write_state(path, state)
    if "24h" in output:
        lead = output["24h"]
        consensus = lead["direction"] if lead["state"] == "RESEARCH_FORECAST" else "WAIT"
    else:
        consensus = "WAIT"
    return {
        "version": MODEL_VERSION,
        "symbol": symbol,
        "state": "AVAILABLE" if output else "WAIT",
        "consensus_24h": consensus,
        "direction": consensus,
        "probability": None,
        "horizons": output,
        "technical_evidence": technical_meta,
        "technical_evidence_by_horizon": technical_by_horizon,
        "context": {
            "dxy_trend": context.get("dxy_trend", "UNKNOWN"),
            "dxy_role": "context_only",
            "news_status": (context.get("news_state") or {}).get("status", "UNKNOWN"),
            "news_role": "context_only",
        },
        "weights": {"statistical": STAT_WEIGHT, "predictive_ai": AI_WEIGHT, "technical": TECH_WEIGHT},
        "calibration": "UNCALIBRATED",
        "trade_vote": False,
        "execution_enabled": False,
        "warning": "موتور ترکیبی پژوهشی است؛ توزیع جهت بازار احتمال برد معامله نیست و تا کالیبراسیون walk-forward رأی معاملاتی نمی‌دهد.",
    }
