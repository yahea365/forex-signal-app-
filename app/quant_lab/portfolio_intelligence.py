"""ELIA QUANT portfolio intelligence.

Research/operator guidance only: this module never places broker orders, changes
broker positions, or promises improved returns. Unknown data fails open with an
explicit status; experimental regime/volatility logic annotates or moves a setup
to WATCHLIST rather than silently deleting it.
"""
from __future__ import annotations

import math
import os
from collections import defaultdict
from typing import Any, Iterable


def _num(value: Any) -> float | None:
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _get(row: Any, key: str) -> Any:
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    for x in values[period:]:
        value = alpha * x + (1.0 - alpha) * value
    return value


def _true_ranges(rows: list[Any]) -> list[float]:
    out = []
    for i, row in enumerate(rows):
        high, low = _num(_get(row, "high")), _num(_get(row, "low"))
        close_prev = _num(_get(rows[i-1], "close")) if i else None
        if high is None or low is None or high < low:
            continue
        out.append(max(high-low, abs(high-close_prev), abs(low-close_prev)) if close_prev else high-low)
    return out


class RegimeEngineRouter:
    """Map real ELIA motor labels to regime families; unknown engines stay visible."""

    ALLOWED = {
        "trend": {"TREND_UP", "TREND_DOWN"},
        "momentum": {"TREND_UP", "TREND_DOWN", "TRANSITION"},
        "breakout": {"TREND_UP", "TREND_DOWN", "TRANSITION", "RANGE"},
        "mean_reversion": {"RANGE"},
        "session_breakout": {"TRANSITION", "TREND_UP", "TREND_DOWN"},
        "carry": {"TREND_UP", "TREND_DOWN"},
        "real_yield": {"TREND_UP", "TREND_DOWN"},
        "reversal": {"TRANSITION", "RANGE"},
    }
    WEIGHTS = {
        "TREND_UP": {"trend": 1.0, "momentum": 0.9, "breakout": 0.7,
                     "session_breakout": 0.5},
        "TREND_DOWN": {"trend": 1.0, "momentum": 0.9, "breakout": 0.7,
                       "session_breakout": 0.5},
        "RANGE": {"mean_reversion": 1.0, "breakout": 0.4, "reversal": 0.6},
        "TRANSITION": {"breakout": 0.9, "session_breakout": 0.8,
                       "momentum": 0.5, "reversal": 0.4},
    }

    def __init__(self, cfg: dict[str, Any] | None = None):
        self.cfg = cfg or {}
        routing = self.cfg.get("routing") or {}
        self.allowed = {k: set(v) for k, v in self.ALLOWED.items()}
        for key, value in (routing.get("allowed") or {}).items():
            self.allowed[str(key)] = set(value)

    @staticmethod
    def family(engine_name: str) -> str | None:
        name = str(engine_name or "").upper().replace("-", "_").replace(" ", "_")
        if "REVERSAL" in name:
            return "reversal"
        if "MEAN_REVERSION" in name or "MEANREV" in name:
            return "mean_reversion"
        if "BREAKOUT" in name:
            return "session_breakout" if "SESSION" in name else "breakout"
        if "REAL_YIELD" in name:
            return "real_yield"
        if "CARRY" in name:
            return "carry"
        if any(x in name for x in ("MULTI_DAY", "SWING", "TREND")):
            return "trend"
        if "SCALP" in name:
            return "breakout"
        if any(x in name for x in ("MOMENTUM", "MOE", "USDJPY", "EIGHT_CORE")):
            return "momentum"
        return None

    def classify(self, h1_rows: Iterable[Any]) -> dict[str, Any]:
        rows = list(h1_rows or [])
        closes = [_num(_get(x, "close")) for x in rows]
        closes = [x for x in closes if x is not None and x > 0]
        if len(closes) < 55:
            return {"regime": "UNKNOWN", "confidence": 0.0,
                    "reason": "INSUFFICIENT_H1_HISTORY"}
        e20, e50 = _ema(closes[-120:], 20), _ema(closes[-200:], 50)
        if e20 is None or e50 is None:
            return {"regime": "UNKNOWN", "confidence": 0.0,
                    "reason": "EMA_HISTORY_INSUFFICIENT"}
        tail = closes[-21:]
        efficiency = abs(tail[-1] - tail[0]) / max(sum(abs(tail[i]-tail[i-1]) for i in range(1, len(tail))), 1e-12)
        slope = (tail[-1] - tail[0]) / max(tail[0], 1e-12)
        separation = abs(e20-e50) / max(closes[-1], 1e-12)
        if e20 > e50 and slope > 0 and efficiency >= 0.28 and separation >= 0.00015:
            regime = "TREND_UP"
        elif e20 < e50 and slope < 0 and efficiency >= 0.28 and separation >= 0.00015:
            regime = "TREND_DOWN"
        elif efficiency <= 0.18:
            regime = "RANGE"
        else:
            regime = "TRANSITION"
        confidence = min(1.0, max(0.0, (efficiency - 0.15) / 0.45))
        return {"regime": regime, "confidence": round(confidence, 3),
                "efficiency": round(efficiency, 4), "ema20": e20, "ema50": e50,
                "reason": "H1_EMA_ALIGNMENT_AND_DIRECTIONAL_EFFICIENCY"}

    def evaluate(self, engine_name: str, regime: str) -> dict[str, Any]:
        family = self.family(engine_name)
        if family is None:
            return {"eligible": True, "family": "UNMAPPED",
                    "weight": 1.0, "state": "UNMAPPED_FAIL_OPEN"}
        # Missing H1 history is not evidence that an engine is in the wrong regime.
        # Fail open with an explicit diagnostic instead of turning every signal into WATCHLIST.
        if regime not in self.WEIGHTS:
            return {"eligible": True, "family": family, "weight": 1.0,
                    "state": "UNKNOWN_REGIME_FAIL_OPEN"}
        allowed = regime in self.allowed.get(family, set())
        weight = float(self.WEIGHTS.get(regime, {}).get(family, 0.0))
        return {"eligible": allowed, "family": family,
                "weight": weight if allowed and weight > 0 else (0.5 if allowed else 0.0),
                "state": "ROUTED" if allowed else "REGIME_MISMATCH"}


class VolatilityFilter:
    """H1 ATR regime classifier; extreme/dead states are annotated, not discarded."""

    def __init__(self, cfg: dict[str, Any] | None = None):
        cfg = cfg or {}
        vol = cfg.get("volatility") or {}
        self.dead_ratio = float(vol.get("dead_ratio", 0.40))
        self.extreme_ratio = float(vol.get("extreme_ratio", 2.00))
        self.lookback = max(30, int(vol.get("lookback_bars", 200)))

    def classify(self, h1_rows: Iterable[Any]) -> dict[str, Any]:
        rows = list(h1_rows or [])
        tr = _true_ranges(rows)
        if len(tr) < self.lookback:
            return {"regime": "UNKNOWN", "atr_ratio": None,
                    "reason": "INSUFFICIENT_H1_ATR_HISTORY"}
        current = sum(tr[-14:]) / 14
        average = sum(tr[-self.lookback:]) / self.lookback
        if average <= 0:
            return {"regime": "UNKNOWN", "atr_ratio": None, "reason": "ZERO_ATR_BASELINE"}
        ratio = current / average
        state = ("DEAD" if ratio < self.dead_ratio else
                 "EXTREME" if ratio > self.extreme_ratio else
                 "ELEVATED" if ratio > 1.5 else "NORMAL")
        return {"regime": state, "atr_ratio": round(ratio, 3),
                "current_atr": round(current, 8), "baseline_atr": round(average, 8),
                "reason": "H1_ATR14_VS_ROLLING_BASELINE"}

    def annotate(self, signal: dict[str, Any], info: dict[str, Any]) -> dict[str, Any]:
        state = info.get("regime", "UNKNOWN")
        cycle = str(signal.get("cycle") or signal.get("engine") or "").upper()
        multiplier = 1.0
        warnings = []
        if state == "DEAD":
            if "SCALP" in cycle:
                multiplier = 0.5
                warnings.append("VOLATILITY_DEAD_SCALP_REVIEW")
            else:
                multiplier = 0.75
        elif state == "ELEVATED":
            multiplier = 0.7
        elif state == "EXTREME":
            multiplier = 0.25
            warnings.append("VOLATILITY_EXTREME_MANUAL_REVIEW")
        signal["volatility_filter"] = {**info, "risk_budget_multiplier": multiplier,
                                       "warnings": warnings, "execution_enabled": False}
        if warnings:
            signal.setdefault("governance", {}).setdefault("warnings", []).extend(warnings)
        return signal


class CorrelationBalancer:
    """Estimate pairwise return correlation and annotate overlapping signal exposure."""

    def __init__(self, cfg: dict[str, Any] | None = None):
        cfg = cfg or {}
        risk = cfg.get("risk") or {}
        self.lookback_days = max(1, int(risk.get("corr_lookback_days", 60)))
        # M15 bars: 4 bars/hour, 24 hours/day. If the feed has less history,
        # use a clearly labelled short-sample fallback rather than pretending
        # that a 60-day matrix was computed.
        self.lookback_bars = max(30, int(risk.get(
            "corr_lookback_bars", self.lookback_days * 24 * 4)))
        self.minimum_fallback_bars = max(30, int(risk.get("corr_min_fallback_bars", 96)))
        self.last_matrix_meta: dict[str, Any] = {
            "state": "NOT_COMPUTED", "requested_lookback_days": self.lookback_days,
            "requested_lookback_bars": self.lookback_bars, "used_lookback_bars": 0,
        }

    def compute_matrix(self, price_data: dict[str, Any]) -> dict[str, dict[str, float]]:
        series: dict[str, dict[int, float]] = {}
        used_by_pair: dict[str, int] = {}
        for pair, rows in (price_data or {}).items():
            values = {}
            for row in rows or []:
                ts = _num(_get(row, "ts") or _get(row, "timestamp"))
                close = _num(_get(row, "close"))
                if ts is not None and close is not None and close > 0:
                    values[int(ts)] = close
            ordered = sorted(values.items())
            available = max(0, len(ordered)-1)
            if available < self.minimum_fallback_bars:
                continue
            used = min(self.lookback_bars, available)
            returns = {}
            for (t0, p0), (t1, p1) in zip(ordered[-used-1:-1], ordered[-used:]):
                if p0 > 0 and p1 > 0:
                    returns[t1] = math.log(p1/p0)
            series[pair] = returns
            used_by_pair[pair] = len(returns)
        matrix: dict[str, dict[str, float]] = {}
        minimum_common = min(self.minimum_fallback_bars, self.lookback_bars)
        for left in series:
            matrix[left] = {}
            for right in series:
                common = sorted(set(series[left]).intersection(series[right]))
                if len(common) < minimum_common:
                    continue
                a = [series[left][t] for t in common]
                b = [series[right][t] for t in common]
                ma, mb = sum(a)/len(a), sum(b)/len(b)
                va = sum((x-ma)**2 for x in a)
                vb = sum((x-mb)**2 for x in b)
                if va <= 1e-18 or vb <= 1e-18:
                    continue
                rho = sum((x-ma)*(y-mb) for x,y in zip(a,b)) / math.sqrt(va*vb)
                matrix[left][right] = max(-1.0, min(1.0, rho))
        used = min(used_by_pair.values()) if used_by_pair else 0
        self.last_matrix_meta = {
            "state": ("READY_FULL_LOOKBACK" if used >= self.lookback_bars
                      else "SHORT_SAMPLE_FALLBACK" if used else "INSUFFICIENT_HISTORY"),
            "requested_lookback_days": self.lookback_days,
            "requested_lookback_bars": self.lookback_bars,
            "used_lookback_bars": used,
            "used_lookback_days_approx": round(used / 96.0, 2),
        }
        return matrix

    def size_multiplier(self, signal: dict[str, Any], active_positions: list[dict[str, Any]],
                        corr_matrix: dict[str, dict[str, float]]) -> dict[str, Any]:
        pair = str(signal.get("pair") or signal.get("symbol") or "").upper()
        direction = str(signal.get("direction") or "").upper()
        multiplier, reasons = 1.0, []
        for pos in active_positions or []:
            other = str(pos.get("pair") or pos.get("symbol") or "").upper()
            other_dir = str(pos.get("direction") or "").upper()
            if other == pair:
                if other_dir == direction:
                    multiplier *= 0.5
                    reasons.append(f"SAME_PAIR_SAME_DIRECTION:{other}")
                else:
                    reasons.append(f"SAME_PAIR_OPPOSING_SIGNAL_CONFLICT:{other}")
                continue
            rho = (corr_matrix.get(pair) or {}).get(other)
            if rho is None:
                continue
            signed_corr = rho * (1.0 if other_dir == direction else -1.0)
            if signed_corr > 0.60:
                factor = math.sqrt((1.0 + signed_corr) / 2.0)
                multiplier *= factor
                reasons.append(f"CORRELATED_EXPOSURE:{other}:{rho:.2f}:{factor:.3f}")
        multiplier = max(0.2, min(1.0, multiplier))
        return {"multiplier": round(multiplier, 3), "reasons": reasons,
                "method": "SIGNED_RETURN_CORRELATION", "execution_enabled": False}


class TradeManager:
    """Create explicit, manual trade-management recommendations; never send orders."""

    def __init__(self, cfg: dict[str, Any] | None = None):
        cfg = cfg or {}
        scale = cfg.get("scale_out") or {}
        trail = cfg.get("trailing") or {}
        tp1 = float(scale.get("tp1", 0.50))
        tp2 = float(scale.get("tp2", 0.30))
        self.tp1_pct = tp1 / 100.0 if tp1 > 1.0 else tp1
        self.tp2_pct = tp2 / 100.0 if tp2 > 1.0 else tp2
        self.chandelier_atr = float(trail.get("chandelier_atr", 3.0))
        self.time_exit_multiple = float(cfg.get("time_exit_multiple", 1.5))

    def manage(self, position: dict[str, Any], current_price: float | None,
               atr_current: float | None, regime: str = "UNKNOWN",
               hours_in_trade: float = 0.0) -> dict[str, Any]:
        direction = str(position.get("direction") or "").upper()
        entry = _num(position.get("entry"))
        stop = _num(position.get("sl") or position.get("stop_loss"))
        tps = [_num(x) for x in (position.get("tps") or position.get("take_profits") or [])]
        tps = [x for x in tps if x is not None]
        price, atr = _num(current_price), _num(atr_current)
        hits = max(0, int(position.get("tp_hits") or 0))
        plan = {
            "tp1_scale_out_pct": round(self.tp1_pct * 100.0, 2),
            "tp2_scale_out_pct": round(self.tp2_pct * 100.0, 2),
            "runner_after_tp2_pct": round(max(0.0, 1.0-self.tp1_pct-self.tp2_pct)*100.0, 2),
            "move_stop_to_breakeven_after_tp1": True,
            "chandelier_after_tp2_atr": self.chandelier_atr,
            "execution_enabled": False,
            "manual_confirmation_required": True,
        }
        if direction not in ("BUY", "SELL") or entry is None or stop is None or not tps:
            return {"action": "MONITOR", "reason": "INCOMPLETE_SIGNAL_LEVELS",
                    "plan": plan, "execution_enabled": False}
        if price is None:
            return {"action": "MONITOR", "reason": "LIVE_EXIT_SIDE_QUOTE_UNAVAILABLE",
                    "plan": plan, "execution_enabled": False}

        # After TP1 the ledger's TP1/TP2 state implies a break-even stop even
        # if the original signal stop has not yet been rewritten.
        effective_stop = max(stop, entry) if direction == "BUY" and hits >= 1 else (
            min(stop, entry) if direction == "SELL" and hits >= 1 else stop)
        # Stop protection is evaluated before targets (conservative ordering).
        stop_hit = price <= effective_stop if direction == "BUY" else price >= effective_stop
        if stop_hit:
            return {"action": "EXIT_AT_STOP_RECOMMENDATION",
                    "reason": "EXECUTABLE_SIDE_PRICE_REACHED_STOP",
                    "execution_enabled": False, "manual_confirmation_required": True,
                    "plan": plan}

        def target_hit(level: float) -> bool:
            return price >= level if direction == "BUY" else price <= level

        if hits == 0 and len(tps) >= 1 and target_hit(tps[0]):
            return {"action": "SCALE_OUT_RECOMMENDATION", "size_pct": self.tp1_pct*100.0,
                    "new_stop": entry, "reason": "TP1_TOUCHED_MOVE_STOP_TO_BREAKEVEN",
                    "plan": plan, "execution_enabled": False}
        if hits == 1 and len(tps) >= 2 and target_hit(tps[1]):
            return {"action": "SCALE_OUT_RECOMMENDATION", "size_pct": self.tp2_pct*100.0,
                    "reason": "TP2_TOUCHED", "plan": plan, "execution_enabled": False}
        if hits >= 2 and len(tps) >= 3 and target_hit(tps[2]):
            return {"action": "CLOSE_REMAINING_RECOMMENDATION",
                    "reason": "TP3_FULL_EXIT", "plan": plan, "execution_enabled": False}

        if hits >= 2 and atr is not None and atr > 0:
            candidate = price - self.chandelier_atr*atr if direction == "BUY" else price + self.chandelier_atr*atr
            tighter = candidate > effective_stop if direction == "BUY" else candidate < effective_stop
            if tighter:
                return {"action": "TRAIL_STOP_RECOMMENDATION", "new_stop": round(candidate, 8),
                        "reason": "CHANDELIER_TIGHTEN_ONLY", "plan": plan, "execution_enabled": False}

        expiry = _num(position.get("expiry_hours")) or 24.0
        if hours_in_trade > expiry*self.time_exit_multiple:
            return {"action": "CLOSE_REMAINING_RECOMMENDATION", "reason": "TIME_EXIT",
                    "plan": plan, "execution_enabled": False}
        if regime == "TRANSITION" and hits >= 1:
            return {"action": "CLOSE_REMAINING_RECOMMENDATION",
                    "reason": "REGIME_TRANSITION_AFTER_TP1", "plan": plan,
                    "execution_enabled": False}
        return {"action": "HOLD", "plan": plan, "execution_enabled": False}


class KellySizer:
    """Half-Kelly research budget. It is not a lot-size or broker-volume calculator."""

    def __init__(self, cfg: dict[str, Any] | None = None):
        cfg = cfg or {}
        risk = cfg.get("risk") or {}
        self.base_risk_pct = _num(risk.get("base_risk_per_trade_pct"))
        self.max_risk_pct = _num(risk.get("half_kelly_max_size_pct"))
        self.kelly_fraction = max(0.0, min(0.5, float(risk.get("kelly_fraction", 0.5))))
        self.min_samples = max(100, int(risk.get("kelly_min_samples", 100)))

    def size(self, p_win: float | None, net_rr: float | None, uncertainty: float | None,
             calibration_samples: int) -> dict[str, Any]:
        if calibration_samples < self.min_samples or p_win is None:
            return {"state": "NOT_CALIBRATED", "risk_budget_pct": None,
                    "method": "BASELINE_NOT_CONFIGURED", "samples": calibration_samples,
                    "execution_enabled": False}
        if self.base_risk_pct is None or self.max_risk_pct is None:
            return {"state": "RISK_LIMITS_NOT_CONFIGURED", "risk_budget_pct": None,
                    "method": "KELLY_DISABLED_UNTIL_EXPLICIT_RISK_LIMITS",
                    "samples": calibration_samples, "execution_enabled": False}
        p = max(0.0, min(1.0, float(p_win)))
        rr = _num(net_rr)
        if rr is None or rr <= 0:
            return {"state": "INVALID_NET_RR", "risk_budget_pct": None,
                    "execution_enabled": False}
        full = (p*rr-(1.0-p))/rr
        if full <= 0:
            return {"state": "NO_STATISTICAL_EDGE", "risk_budget_pct": 0.0,
                    "kelly_full": round(full, 4), "execution_enabled": False}
        unc = _num(uncertainty)
        penalty = 1.0 - max(0.0, min(1.0, unc if unc is not None else 1.0))*0.5
        raw_pct = full*self.kelly_fraction*penalty*100.0
        cap = min(self.max_risk_pct, self.base_risk_pct*2.0)
        final = min(max(0.0, raw_pct), max(0.0, cap))
        return {"state": "HALF_KELLY_RESEARCH_ONLY", "risk_budget_pct": round(final, 4),
                "kelly_full": round(full, 4), "uncertainty_penalty": round(penalty, 3),
                "samples": calibration_samples, "execution_enabled": False}


def apply_regime_and_volatility(symbol_result: dict[str, Any], h1_rows: list[Any],
                                cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    router = RegimeEngineRouter(cfg)
    regime = router.classify(h1_rows)
    vol_filter = VolatilityFilter(cfg)
    vol = vol_filter.classify(h1_rows)
    symbol_result["portfolio_intelligence"] = {
        "regime": regime, "volatility": vol,
        "router_policy": "KNOWN_MISMATCH_TO_WATCHLIST_UNKNOWN_FAIL_OPEN",
        "execution_enabled": False,
    }
    for signal in symbol_result.get("signals") or []:
        engine = signal.get("motor_id") or signal.get("engine") or signal.get("source") or signal.get("cycle") or "UNKNOWN"
        route = router.evaluate(str(engine), str(regime.get("regime") or "UNKNOWN"))
        signal["regime_routing"] = route
        governance = signal.get("governance") if isinstance(signal.get("governance"), dict) else {}
        signal["governance"] = governance
        warnings = governance.setdefault("warnings", [])
        if route["state"] == "REGIME_MISMATCH":
            if "REGIME_ENGINE_MISMATCH" not in warnings:
                warnings.append("REGIME_ENGINE_MISMATCH")
        # Preserve the raw motor output. Weighted values are separate audit fields.
        raw_score = _num(signal.get("score"))
        raw_confidence = _num(signal.get("confidence"))
        weight = float(route.get("weight", 1.0))
        route["weighted_score"] = round(raw_score * weight, 5) if raw_score is not None else None
        route["weighted_confidence"] = round(raw_confidence * weight, 5) if raw_confidence is not None else None
        route["execution_enabled"] = False
        vol_filter.annotate(signal, vol)
        vol_mult = _num((signal.get("volatility_filter") or {}).get("risk_budget_multiplier")) or 1.0
        route_mult = weight if route.get("eligible") else 0.5
        risk = signal.get("risk_governance") if isinstance(signal.get("risk_governance"), dict) else {}
        old_mult = _num(risk.get("risk_budget_multiplier")) or 1.0
        risk["risk_budget_multiplier"] = round(min(old_mult, route_mult * vol_mult), 4)
        risk["regime_weight"] = weight
        risk["volatility_multiplier"] = vol_mult
        risk["execution_enabled"] = False
        signal["risk_governance"] = risk
    return symbol_result


def apply_correlation_and_trade_management(analysis: dict[str, Any],
                                           snapshot: dict[str, Any],
                                           cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Apply correlation sizing to ledger-open signals plus this scan's candidates.

    ELIA QUANT has no broker-position connector. Existing signal-history rows are
    therefore explicitly treated as tracked signal exposure, never broker positions.
    """
    cfg = cfg or {}
    bars = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    pairs = ("EURUSD", "GBPUSD", "USDJPY")
    price_data = {pair: ((bars.get(pair) or {}).get("M15") or []) for pair in pairs}
    balancer = CorrelationBalancer(cfg)
    matrix = balancer.compute_matrix(price_data)

    # Reuse the persistent signal lifecycle as the only available source of open
    # tracked exposures. No broker account or order state is inferred.
    try:
        from .auto_signal_history import list_signal_history
        history = list_signal_history(limit=300)
        open_items = [row for row in (history.get("items") or [])
                      if str(row.get("status") or "").upper() in ("OPEN", "TP1", "TP2")]
    except Exception:
        open_items = []

    positions: list[dict[str, Any]] = []
    for row in open_items:
        pair = str(row.get("symbol") or "").upper()
        direction = str(row.get("direction") or "").upper()
        if pair in pairs and direction in ("BUY", "SELL"):
            positions.append({"pair": pair, "direction": direction,
                              "entry": _num(row.get("entry")), "source": "SIGNAL_LEDGER",
                              "signal_id": row.get("id")})

    decisions = ((analysis.get("meta_governance") or {}).get("decisions") or [])
    eligible = [d for d in decisions if str(d.get("decision") or "").upper()
                in ("ACTIVE", "ACCEPTED", "REVIEW", "WATCHLIST")]
    signal_rows = []
    for pair, item in (analysis.get("symbols") or {}).items():
        if isinstance(item, dict):
            for sig in item.get("signals") or []:
                if isinstance(sig, dict):
                    signal_rows.append((str(pair).upper(), sig))

    # Match the controller's original candidate index first; fall back to a
    # pip-tolerant pair/direction/entry match so numeric formatting cannot skip it.
    for decision in eligible:
        pair = str(decision.get("symbol") or "").upper()
        direction = str(decision.get("direction") or "").upper()
        entry = _num(decision.get("entry"))
        if pair not in pairs or direction not in ("BUY", "SELL") or entry is None:
            continue
        matching = []
        candidate_index = decision.get("candidate_index")
        for sig_pair, sig in signal_rows:
            if sig_pair != pair or str(sig.get("direction") or "").upper() != direction:
                continue
            sig_entry = _num(sig.get("entry"))
            pip = 0.01 if pair.endswith("JPY") else 0.0001
            if sig_entry is not None and abs(sig_entry-entry) <= pip*0.05:
                matching.append(sig)
        bal = balancer.size_multiplier({"pair": pair, "direction": direction},
                                       positions, matrix)
        for sig in matching:
            sig["portfolio_correlation"] = {
                **bal,
                "tracked_open_exposures": len(open_items),
                "matrix_state": balancer.last_matrix_meta.get("state"),
            }
            risk = sig.get("risk_governance") if isinstance(sig.get("risk_governance"), dict) else {}
            existing = _num(risk.get("risk_budget_multiplier")) or 1.0
            risk["risk_budget_multiplier"] = round(max(0.0, min(1.0, existing*bal["multiplier"])), 4)
            risk["correlation_multiplier"] = bal["multiplier"]
            risk["execution_enabled"] = False
            sig["risk_governance"] = risk
        # Include the accepted candidate as exposure for subsequent candidates in
        # this same scan, so correlated EUR/GBP setups do not each receive 1.0.
        positions.append({"pair": pair, "direction": direction,
                          "entry": entry, "source": "CURRENT_SCAN"})

    quotes = snapshot.get("quotes") if isinstance(snapshot.get("quotes"), dict) else {}
    now_ms = _num(snapshot.get("now_ms")) or __import__("time").time()*1000
    open_management = []
    h1_atr: dict[str, float | None] = {}
    regimes = {}
    for pair, item in (analysis.get("symbols") or {}).items():
        if not isinstance(item, dict):
            continue
        h1 = (bars.get(pair) or {}).get("H1") or []
        atrs = _true_ranges(h1)
        h1_atr[pair] = sum(atrs[-14:])/14 if len(atrs) >= 14 else None
        regimes[pair] = str((item.get("portfolio_intelligence") or {}).get("regime", {}).get("regime") or "UNKNOWN")
        q = quotes.get(pair) or {}
        bid, ask = _num(q.get("bid")), _num(q.get("ask"))
        for sig in item.get("signals") or []:
            if not isinstance(sig, dict):
                continue
            direction = str(sig.get("direction") or "").upper()
            current = bid if direction == "BUY" else ask if direction == "SELL" else None
            try:
                from .observer import feedback_for_engine
                engine = str(sig.get("motor_id") or sig.get("engine") or sig.get("source") or "UNKNOWN")
                feedback = feedback_for_engine(engine, sig.get("score"))
            except Exception:
                feedback = {"calibration_state": "NOT_CALIBRATED",
                            "calibration_samples": 0, "calibrated_p_win": None}
            tps = sig.get("take_profits") or []
            entry, stop = _num(sig.get("entry")), _num(sig.get("stop_loss"))
            tp1 = _num(tps[0]) if tps else None
            rr = (abs(tp1-entry)/abs(entry-stop)
                  if entry is not None and stop is not None and tp1 is not None and abs(entry-stop)>0
                  else None)
            kelly = KellySizer(cfg).size(
                feedback.get("calibrated_p_win"), rr, sig.get("uncertainty"),
                int(feedback.get("calibration_samples") or 0))
            sig["adaptive_kelly"] = {
                **kelly, "calibration_state": feedback.get("calibration_state"),
                "note": "RESEARCH_RISK_BUDGET_NOT_LOT_SIZE",
            }
            status_hits = {"TP1": 1, "TP2": 2}
            hits = int(sig.get("tp_hits") or status_hits.get(str(sig.get("status") or "").upper(), 0))
            expiry_hours = _num(sig.get("expiry_hours"))
            expiry_minutes = _num(sig.get("expires_minutes"))
            if expiry_hours is None and expiry_minutes is not None and expiry_minutes > 0:
                expiry_hours = expiry_minutes / 60.0
            sig["trade_management"] = TradeManager(cfg).manage(
                {"entry": entry, "sl": stop, "tps": tps, "direction": direction,
                 "tp_hits": hits, "expiry_hours": expiry_hours if expiry_hours is not None else 24.0},
                current, h1_atr.get(pair), regimes.get(pair, "UNKNOWN"), 0.0)

    # Evaluate existing open tracked signals separately from newly generated candidates.
    manager = TradeManager(cfg)
    for row in open_items:
        pair = str(row.get("symbol") or "").upper()
        if pair not in pairs:
            continue
        direction = str(row.get("direction") or "").upper()
        q = quotes.get(pair) or {}
        current = _num(q.get("bid" if direction == "BUY" else "ask"))
        status = str(row.get("status") or "OPEN").upper()
        hits = {"OPEN": 0, "TP1": 1, "TP2": 2}.get(status, 0)
        age_hours = max(0.0, (now_ms-int(row.get("created_ms") or now_ms))/3_600_000)
        tps = row.get("take_profits") or []
        expiry_minutes = _num(row.get("expires_minutes"))
        expiry_hours = expiry_minutes / 60.0 if expiry_minutes is not None and expiry_minutes > 0 else 24.0
        action = manager.manage(
            {"entry": row.get("entry"), "sl": row.get("stop_loss"), "tps": tps,
             "direction": direction, "tp_hits": hits, "expiry_hours": expiry_hours},
            current, h1_atr.get(pair), regimes.get(pair, "UNKNOWN"), age_hours)
        open_management.append({
            "signal_id": row.get("id"), "symbol": pair, "direction": direction,
            "status": status, "entry": row.get("entry"), "current_price": current,
            "created_ms": row.get("created_ms"), "management": action,
            "execution_enabled": False, "manual_confirmation_required": True,
        })

    analysis["open_position_management"] = open_management
    analysis["portfolio_correlation_matrix"] = matrix
    analysis["portfolio_intelligence"] = {
        "modules": ["REGIME_ENGINE_ROUTER", "CORRELATION_BALANCER",
                    "TRADE_MANAGEMENT", "ADAPTIVE_KELLY", "VOLATILITY_FILTER"],
        "positions_basis": "OPEN_SIGNAL_LEDGER_PLUS_CURRENT_SCAN_CANDIDATES_NOT_BROKER_POSITIONS",
        "open_tracked_signals": len(open_items),
        "correlation_matrix_state": balancer.last_matrix_meta.get("state"),
        "correlation_matrix_meta": balancer.last_matrix_meta,
        "kelly_state": "CALIBRATION_AND_EXPLICIT_RISK_LIMITS_REQUIRED",
        "execution_enabled": False,
    }
    return analysis