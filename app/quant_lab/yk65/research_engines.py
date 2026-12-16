"""Eight isolated YK65 research engines.

These engines compute causal, descriptive diagnostics and one-step statistical
baseline estimates from completed shared-cache candles. They are research
instrumentation and uncalibrated numeric research signals, not approved trade signals or historical
METHOD-001..070 implementations. No execution or ELIA QUANT writes occur.
"""
from __future__ import annotations

import math
from .turning_point_forecast import bootstrap_path_extrema
from typing import Any

SYMBOLS = ("EURUSD", "GBPUSD")
HORIZONS = {
    "SCALP": "M5",
    "SWING": "H1",
    "MULTI_DAY": "H4",
}
ENGINE_SPECS = (
    ("E1", "PRICE_DYNAMICS", "Price Dynamics"),
    ("E2", "WAVE_STRUCTURE", "Wave Structure"),
    ("E3", "WAVELET_SIGNAL", "Wavelet & Signal Processing"),
    ("E4", "TURNING_POINT", "Turning-Point Intelligence"),
    ("E5", "REGIME_CYCLES", "Market Regime & Cycles"),
    ("E6", "STATISTICAL_FORECAST", "Statistical Forecasting"),
    ("E7", "CROSS_MARKET_CONTEXT", "Cross-Market & Causal Context"),
    ("E8", "UNCERTAINTY_VALIDATION", "Uncertainty & Validation"),
)
Z90 = 1.6448536269514722
FORECAST_STEPS = {"SCALP": 12, "SWING": 8, "MULTI_DAY": 30}  # 30 H4 bars ~= five trading sessions


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validated_bars(snapshot: dict, symbol: str, frame: str) -> list[dict] | None:
    root = snapshot.get("bars")
    if not isinstance(root, dict):
        return None
    symbol_root = root.get(symbol)
    if not isinstance(symbol_root, dict):
        return None
    rows = symbol_root.get(frame)
    if not isinstance(rows, list) or len(rows) < 60:
        return None
    out = []
    previous_ts = -1
    for row in rows:
        if not isinstance(row, dict):
            return None
        ts = row.get("ts")
        values = [row.get(k) for k in ("open", "high", "low", "close")]
        if not isinstance(ts, int) or isinstance(ts, bool) or ts <= previous_ts:
            return None
        if row.get("complete") is False or not all(_finite(v) and v > 0 for v in values):
            return None
        op, hi, lo, cl = map(float, values)
        if lo > min(op, cl) or hi < max(op, cl) or lo > hi:
            return None
        previous_ts = ts
        out.append({"ts": ts, "open": op, "high": hi, "low": lo, "close": cl})
    return out


def _returns(closes: list[float]) -> list[float]:
    return [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def _std(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _atr(bars: list[dict], n: int = 14) -> float:
    tr = []
    for i, b in enumerate(bars):
        prev = bars[i - 1]["close"] if i else b["close"]
        tr.append(max(b["high"] - b["low"], abs(b["high"] - prev), abs(b["low"] - prev)))
    return _mean(tr[-n:])


def _base(engine_id: str, symbol: str, horizon: str, frame: str,
          snapshot_id: str | None, state: str = "READY", reason: str | None = None) -> dict:
    return {
        "engine_id": engine_id, "symbol": symbol, "horizon": horizon,
        "timeframe": frame, "snapshot_id": snapshot_id,
        "state": state, "reason": reason,
        "implementation_status": "IMPLEMENTED_RESEARCH_DIAGNOSTIC",
        "scientific_status": "NOT_VALIDATED",
        "historical_method_mapping": "NONE_CLAIMED",
        "calibrated_probability": None, "execution_enabled": False,
        "read_only": True,
    }


def _wavelet_energies(rs: list[float]) -> dict[str, float]:
    # Causal trailing-window Haar detail-energy estimates; no centered transform.
    result = {}
    for scale in (1, 2, 4, 8):
        block = 2 * scale
        details = []
        usable = rs[-(len(rs) // block * block):]
        for i in range(0, len(usable), block):
            left = usable[i:i + scale]
            right = usable[i + scale:i + block]
            if len(left) == scale and len(right) == scale:
                details.append((_mean(left) - _mean(right)) / math.sqrt(2.0))
        result[f"scale_{scale}"] = _mean([x * x for x in details]) if details else 0.0
    return result

def _wavelet_detail_series(rs: list[float], *, max_points: int = 128) -> dict[str, list[dict[str, float | int]]]:
    """Return trailing-window Haar detail coefficients for charting, not signals."""
    values = rs[-max_points:]
    result: dict[str, list[dict[str, float | int]]] = {}
    for scale in (1, 2, 4, 8):
        block = 2 * scale
        usable_count = len(values) // block * block
        usable = values[-usable_count:] if usable_count else []
        coefficients = []
        for offset in range(0, len(usable), block):
            left = usable[offset:offset + scale]
            right = usable[offset + scale:offset + block]
            if len(left) == scale and len(right) == scale:
                coefficients.append({
                    "index": len(values) - usable_count + offset + block,
                    "value": (_mean(left) - _mean(right)) / math.sqrt(2.0),
                })
        result[f"scale_{scale}"] = coefficients
    return result


def _correlation(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 20:
        return None
    x, y = a[-n:], b[-n:]
    mx, my = _mean(x), _mean(y)
    sx, sy = _std(x), _std(y)
    if sx <= 0 or sy <= 0:
        return None
    return sum((u - mx) * (v - my) for u, v in zip(x, y)) / ((n - 1) * sx * sy)


def _dxy_bars(snapshot: dict, frame: str) -> list[dict] | None:
    root = snapshot.get("bars")
    if isinstance(root, dict):
        dxy_root = root.get("DXY")
        if isinstance(dxy_root, dict) and isinstance(dxy_root.get(frame), list):
            return dxy_root[frame]
    dxy = snapshot.get("dxy")
    if isinstance(dxy, dict):
        rows = dxy.get("bars") or dxy.get("candles")
        if isinstance(rows, list) and frame == "H1":
            return rows
    return None


def _evaluate(engine_id: str, symbol: str, horizon: str, frame: str,
              bars: list[dict], snapshot: dict) -> dict:
    closes = [b["close"] for b in bars]
    rs = _returns(closes)
    atr = _atr(bars)
    last = closes[-1]
    result = _base(engine_id, symbol, horizon, frame, snapshot.get("snapshot_id"))
    if not _finite(atr) or atr <= 0 or len(rs) < 40:
        result.update(state="WAIT", reason="INSUFFICIENT_VALID_HISTORY")
        return result

    if engine_id == "E1":
        v0, v1, v2 = rs[-1], rs[-2], rs[-3]
        result["metrics"] = {
            "log_return_velocity": v0,
            "acceleration": v0 - v1,
            "jerk": v0 - 2 * v1 + v2,
            "atr": atr,
            "atr_normalized_velocity": (last * v0) / atr,
        }
    elif engine_id == "E2":
        move5 = math.log(last / closes[-6])
        move20 = math.log(last / closes[-21])
        hi20 = max(b["high"] for b in bars[-20:])
        lo20 = min(b["low"] for b in bars[-20:])
        direction = "UP" if move20 > 0 else "DOWN" if move20 < 0 else "FLAT"
        retracement = ((hi20 - last) if direction == "UP" else (last - lo20)) / atr
        result["wave_state"] = {
            "direction": direction, "five_bar_log_move": move5,
            "twenty_bar_log_move": move20, "rolling_high_20": hi20,
            "rolling_low_20": lo20, "distance_from_extreme_atr": retracement,
            "pivot_confirmation": "NOT_INFERRED_WITHOUT_FUTURE_BARS",
        }
        if frame == "H4":
            from .wave_hierarchy import attach_parent_waves, identify_atr_adaptive_swings
            result["medium_wave_structure"] = identify_atr_adaptive_swings(
                bars, pip_size=0.0001, atr_period=14, reversal_atr=1.25,
                timeframe="H4", frame_ms=14_400_000, wave_class="MEDIUM_WAVE"
            )
            daily_bars = _validated_bars(snapshot, symbol, "D1")
            result["major_wave_structure"] = (
                identify_atr_adaptive_swings(
                    daily_bars, pip_size=0.0001, atr_period=14, reversal_atr=1.25,
                    timeframe="D1", frame_ms=86_400_000, wave_class="MAJOR_WAVE"
                ) if daily_bars else {
                    "state": "WAIT", "reason": "VALID_D1_HISTORY_UNAVAILABLE",
                    "timeframe": "D1", "wave_class": "MAJOR_WAVE", "waves": []
                }
            )
            result["medium_wave_structure"] = attach_parent_waves(
                result["medium_wave_structure"], result["major_wave_structure"]
            )
        result["wave_hierarchy"] = {
            "major_wave_timeframe": "D1",
            "medium_wave_timeframe": "H4",
            "wavelet_timeframes": ["M15", "M5"],
            "wavelet_max_duration_minutes": 30,
            "medium_waves_are_not_wavelets": True,
        }
    elif engine_id == "E3":
        result["wavelet"] = {
            "transform": "CAUSAL_TRAILING_HAAR_DETAIL_ENERGY",
            "detail_energy": _wavelet_energies(rs[-128:]),
            "detail_series": _wavelet_detail_series(rs[-128:]),
            "predictive_validity": "NOT_ESTABLISHED",
        }
    elif engine_id == "E4":
        prior = _mean(rs[-15:-5])
        recent = _mean(rs[-5:])
        decay = abs(prior) - abs(recent)
        top = max(0.0, min(1.0, decay / (abs(prior) + _std(rs[-20:]) + 1e-12))) if prior > 0 else 0.0
        bottom = max(0.0, min(1.0, decay / (abs(prior) + _std(rs[-20:]) + 1e-12))) if prior < 0 else 0.0
        recent_high = max(b["high"] for b in bars[-20:])
        recent_low = min(b["low"] for b in bars[-20:])
        result["turning_risk"] = {
            "top_risk_score": top, "bottom_risk_score": bottom,
            "score_type": "HEURISTIC_UNCALIBRATED_NOT_PROBABILITY",
            "prior_mean_return": prior, "recent_mean_return": recent,
        }
        result["turning_point_candidates"] = {
            "top_price_zone": {
                "lower": max(0.0, recent_high - 0.5 * atr),
                "upper": recent_high + 0.5 * atr,
                "anchor": "HIGHEST_HIGH_LAST_20_COMPLETED_BARS",
            },
            "bottom_price_zone": {
                "lower": max(0.0, recent_low - 0.5 * atr),
                "upper": recent_low + 0.5 * atr,
                "anchor": "LOWEST_LOW_LAST_20_COMPLETED_BARS",
            },
            "zone_width_atr": 1.0,
            "time_to_turn": None,
            "time_estimation_status": "NOT_ESTIMATED_NO_VALIDATED_TIME_MODEL",
            "price_zone_status": "STRUCTURAL_REFERENCE_NOT_PREDICTED_TURNING_PRICE",
            "probability": None,
        }
        result["bootstrap_extrema_forecast"] = bootstrap_path_extrema(
            bars,
            FORECAST_STEPS[horizon],
            frame_ms={"M5": 300_000, "H1": 3_600_000, "H4": 14_400_000}[frame],
            snapshot_id=snapshot.get("snapshot_id"),
        )
    elif engine_id == "E5":
        short_vol, long_vol = _std(rs[-10:]), _std(rs[-40:])
        drift, vol = _mean(rs[-20:]), _std(rs[-20:])
        strength = abs(drift) / vol if vol > 0 else 0.0
        regime = "VOLATILITY_EXPANSION" if long_vol > 0 and short_vol / long_vol > 1.5 else (
            "TRENDING_CANDIDATE" if strength > 0.5 else "RANGE_CANDIDATE")
        result["regime"] = {
            "label": regime, "trend_strength": strength,
            "short_to_long_volatility_ratio": short_vol / long_vol if long_vol > 0 else None,
            "threshold_status": "PROVISIONAL_HEURISTIC_NOT_VALIDATED",
        }
    elif engine_id == "E6":
        sample = rs[-40:]
        mu, sigma = _mean(sample), _std(sample)
        q = {
            "q05": last * math.exp(mu - Z90 * sigma),
            "q50": last * math.exp(mu),
            "q95": last * math.exp(mu + Z90 * sigma),
        }
        steps = FORECAST_STEPS[horizon]
        path = []
        for step in range(1, steps + 1):
            cumulative_sigma = sigma * math.sqrt(step)
            center = last * math.exp(mu * step)
            frame_ms = {"M5": 300_000, "H1": 3_600_000, "H4": 14_400_000}[frame]
            path.append({
                "step": step, "bars_ahead": step,
                "event_time_ms": int(bars[-1]["ts"] + frame_ms + (step - 1) * frame_ms),
                "q05": center * math.exp(-Z90 * cumulative_sigma),
                "q50": center,
                "q95": center * math.exp(Z90 * cumulative_sigma),
            })
        result["next_bar_baseline"] = {
            "model": "GAUSSIAN_INDEPENDENT_INCREMENT_BASELINE",
            "sample_count": len(sample), "mean_log_return": mu,
            "std_log_return": sigma, "price_quantiles": q,
            "assumption": "NORMAL_LOG_RETURN_WITH_INDEPENDENT_FUTURE_INCREMENTS",
            "calibration_status": "NOT_CALIBRATED",
            "scope": "RESEARCH_BASELINE_NOT_A_CALIBRATED_FORECAST",
        }
        result["probabilistic_price_path"] = {
            "steps": steps, "timeframe": frame,
            "distribution": "GAUSSIAN_CUMULATIVE_LOG_RETURN_APPROXIMATION",
            "path_quantiles": path, "path_dependence": "NOT_MODELED",
            "calibration_status": "NOT_CALIBRATED",
            "not_a_turning_point_distribution": True,
        }
    elif engine_id == "E7":
        dxy_rows = _dxy_bars(snapshot, frame)
        corr = None
        if isinstance(dxy_rows, list):
            aligned = {r.get("ts"): r.get("close") for r in dxy_rows
                       if isinstance(r, dict) and isinstance(r.get("ts"), int)
                       and _finite(r.get("close")) and r.get("close", 0) > 0}
            pair_rs, dxy_rs = [], []
            for i in range(1, len(bars)):
                t0, t1 = bars[i - 1]["ts"], bars[i]["ts"]
                if t0 in aligned and t1 in aligned:
                    pair_rs.append(math.log(closes[i] / closes[i - 1]))
                    dxy_rs.append(math.log(aligned[t1] / aligned[t0]))
            corr = _correlation(pair_rs, dxy_rs)
        result["cross_market"] = {
            "dxy_return_correlation": corr,
            "relationship_status": "ASSOCIATION_ONLY_NOT_CAUSAL",
            "data_status": "AVAILABLE" if corr is not None else "DXY_ALIGNED_HISTORY_UNAVAILABLE",
        }
    elif engine_id == "E8":
        half = len(rs) // 2
        first, second = _mean(rs[:half]), _mean(rs[half:])
        vol = _std(rs[-40:])
        result["uncertainty_diagnostics"] = {
            "valid_bar_count": len(bars), "return_volatility": vol,
            "drift_shift_abs": abs(second - first),
            "drift_stability_ratio": abs(second - first) / (vol + 1e-12),
            "uncertainty_status": "HIGH" if vol > 0 and abs(second-first) > 2*vol else "UNASSESSED",
            "probability_calibration": "NOT_AVAILABLE",
            "data_availability_timestamp_quality": "CURRENT_SHARED_SNAPSHOT_ONLY",
        }
    return result



def _build_wave_lab(snapshot: dict[str, Any], symbol: str) -> dict[str, Any]:
    """Build read-only, real-candle D1/H4/M15/M5 wave hierarchy for YK65 UI."""
    from .wave_hierarchy import attach_parent_waves, identify_atr_adaptive_swings

    specs = {
        "D1": (86_400_000, "MAJOR_WAVE"),
        "H4": (14_400_000, "MEDIUM_WAVE"),
        "M15": (900_000, "WAVELET"),
        "M5": (300_000, "WAVELET"),
    }
    raw: dict[str, dict[str, Any]] = {}
    for timeframe, (frame_ms, wave_class) in specs.items():
        bars = _validated_bars(snapshot, symbol, timeframe)
        if bars is None:
            raw[timeframe] = {
                "state": "WAIT", "reason": "VALID_CLOSED_BAR_HISTORY_UNAVAILABLE",
                "timeframe": timeframe, "wave_class": wave_class,
                "candles": [], "waves": [], "method_status": "NOT_COMPUTED",
            }
            continue
        structure = identify_atr_adaptive_swings(
            bars, pip_size=0.0001, atr_period=14, reversal_atr=1.25,
            timeframe=timeframe, frame_ms=frame_ms, wave_class=wave_class,
        )
        raw[timeframe] = {
            **structure,
            "candles": [
                {"ts": b["ts"], "open": b["open"], "high": b["high"],
                 "low": b["low"], "close": b["close"]}
                for b in bars[-100:]
            ],
            "wavelet_detail_energy": (
                _wavelet_energies(_returns([b["close"] for b in bars][-129:]))
                if timeframe in ("M15", "M5") else None
            ),
            "wavelet_detail_series": (
                _wavelet_detail_series(_returns([b["close"] for b in bars][-129:]))
                if timeframe in ("M15", "M5") else None
            ),
        }
    if raw["H4"].get("state") == "READY" and raw["D1"].get("state") == "READY":
        raw["H4"] = attach_parent_waves(raw["H4"], raw["D1"])
    for timeframe in ("M15", "M5"):
        if raw[timeframe].get("state") == "READY" and raw["H4"].get("state") == "READY":
            raw[timeframe] = attach_parent_waves(raw[timeframe], raw["H4"])
    return {
        "state": "READY" if raw["H4"].get("state") == "READY" else "PARTIAL",
        "symbol": symbol,
        "layers": raw,
        "hierarchy": {
            "major": "D1", "medium": "H4",
            "wavelets": ["M15", "M5"],
            "wavelet_max_duration_minutes": 30,
            "H4_is_wavelet": False,
        },
        "data_policy": "VALIDATED_CLOSED_REAL_CANDLES_ONLY",
        "method_status": "CAUSAL_ATR_ADAPTIVE_DESCRIPTIVE_HEURISTIC_NOT_VALIDATED",
        "predictive_validity": "NOT_ESTABLISHED",
        "execution_enabled": False,
    }

def run_research_engines(snapshot: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Run 8 conceptual research engines × 2 pairs × 3 horizons (48 slots)."""
    outputs = []
    valid = isinstance(snapshot, dict) and snapshot.get("data_valid") is True
    for symbol in SYMBOLS:
        for horizon, frame in HORIZONS.items():
            bars = _validated_bars(snapshot, symbol, frame) if valid else None
            for engine_id, _key, _name in ENGINE_SPECS:
                if bars is None:
                    item = _base(engine_id, symbol, horizon, frame,
                                 snapshot.get("snapshot_id") if isinstance(snapshot, dict) else None,
                                 state="WAIT", reason="VALID_CLOSED_BAR_SNAPSHOT_REQUIRED")
                else:
                    try:
                        item = _evaluate(engine_id, symbol, horizon, frame, bars, snapshot)
                    except (ArithmeticError, KeyError, TypeError, ValueError, OverflowError):
                        item = _base(engine_id, symbol, horizon, frame, snapshot.get("snapshot_id"),
                                     state="WAIT", reason="ENGINE_INPUT_VALIDATION_FAILED")
                item["engine_name"] = next(name for eid, _key, name in ENGINE_SPECS if eid == engine_id)
                if bars is not None and engine_id in {"E2", "E3", "E6"}:
                    item["chart_series"] = [{"ts": bar["ts"], "close": bar["close"]} for bar in bars[-120:]]
                if bars is not None and engine_id == "E2":
                    item["wave_lab"] = _build_wave_lab(snapshot, symbol)
                if bars is not None and engine_id == "E6":
                    path = (item.get("probabilistic_price_path") or {}).get("path_quantiles") or []
                    if path:
                        final = path[-1]
                        current = float(bars[-1]["close"])
                        median = float(final.get("q50", current))
                        lower = float(final.get("q05", current))
                        upper = float(final.get("q95", current))
                        uncertainty = max(current - lower, upper - current, 1e-12)
                        delta = median - current
                        threshold = 0.25 * uncertainty
                        side = "BUY" if delta > threshold else "SELL" if delta < -threshold else "WAIT"
                        item["numeric_signal"] = {
                            "side": side, "entry_reference": current,
                            "target_price": median if side != "WAIT" else None,
                            "protective_boundary": lower if side == "BUY" else upper if side == "SELL" else None,
                            "expected_change": delta, "expected_change_percent": (delta / current) * 100.0,
                            "forecast_horizon_bars": len(path), "forecast_horizon_timeframe": frame,
                            "price_range_q05_q95": {"lower": lower, "upper": upper},
                            "score_status": "UNCALIBRATED_STATISTICAL_BASELINE_NOT_WIN_PROBABILITY",
                            "scientific_status": "NOT_VALIDATED", "execution_enabled": False,
                        }
                outputs.append(item)
    return outputs
