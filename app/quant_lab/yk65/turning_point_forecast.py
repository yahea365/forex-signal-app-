"""Deterministic empirical-bootstrap forecast of future OHLC path extrema.

This is a research baseline, not a calibrated turning-point probability model.
It estimates the distribution of the maximum future HIGH and minimum future LOW
inside a fixed bar horizon, plus the time indices at which those extrema occur.
It does not claim that either extremum is a confirmed reversal or a tradable pivot.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from typing import Any

_FRAME_MS = {"M5": 300_000, "H1": 3_600_000, "H4": 14_400_000}


def _quantile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("BOOTSTRAP_SAMPLE_EMPTY")
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(ordered[lower])
    weight = position - lower
    return float(ordered[lower] * (1.0 - weight) + ordered[upper] * weight)


def _validate_bars(bars: Any, frame_ms: int) -> list[dict[str, float | int]]:
    if not isinstance(bars, list) or len(bars) < 41:
        raise ValueError("INSUFFICIENT_BOOTSTRAP_HISTORY")
    if not isinstance(frame_ms, int) or isinstance(frame_ms, bool) or frame_ms not in _FRAME_MS.values():
        raise ValueError("UNSUPPORTED_FRAME_DURATION")
    clean = []
    previous_ts = -1
    for bar in bars:
        if not isinstance(bar, dict):
            raise ValueError("INVALID_OHLC_BAR")
        ts = bar.get("ts")
        values = [bar.get(key) for key in ("open", "high", "low", "close")]
        if not isinstance(ts, int) or isinstance(ts, bool) or ts <= previous_ts:
            raise ValueError("INVALID_BAR_TIMESTAMP")
        if any(not isinstance(value, (int, float)) or isinstance(value, bool)
               or not math.isfinite(value) or value <= 0 for value in values):
            raise ValueError("INVALID_OHLC_PRICE")
        op, high, low, close = map(float, values)
        if low > min(op, close) or high < max(op, close) or low > high:
            raise ValueError("INVALID_OHLC_GEOMETRY")
        clean.append({"ts": ts, "open": op, "high": high, "low": low, "close": close})
        previous_ts = ts
    return clean


def bootstrap_path_extrema(
    bars: list[dict[str, Any]],
    horizon_steps: int,
    *,
    frame_ms: int,
    snapshot_id: str | None = None,
    simulations: int = 512,
) -> dict[str, Any]:
    """Return reproducible quantiles for future path high/low and their timing.

    Historical per-bar tuples (close-to-close log return, upper wick excursion,
    lower wick excursion) are resampled together to preserve their empirical
    within-bar association. Future increments are assumed exchangeable/i.i.d.;
    path dependence and regime transitions are not modelled.
    """
    if not isinstance(horizon_steps, int) or isinstance(horizon_steps, bool) or horizon_steps < 1:
        raise ValueError("INVALID_HORIZON_STEPS")
    if not isinstance(simulations, int) or isinstance(simulations, bool) or not 128 <= simulations <= 20_000:
        raise ValueError("INVALID_SIMULATION_COUNT")
    clean = _validate_bars(bars, frame_ms)

    samples: list[tuple[float, float, float]] = []
    for previous, current in zip(clean[:-1], clean[1:]):
        ret = math.log(current["close"] / previous["close"])
        upper = math.log(current["high"] / current["close"])
        lower = math.log(current["close"] / current["low"])
        if not all(math.isfinite(value) for value in (ret, upper, lower)) or upper < 0 or lower < 0:
            raise ValueError("INVALID_BOOTSTRAP_INCREMENT")
        samples.append((ret, upper, lower))
    if len(samples) < 40:
        raise ValueError("INSUFFICIENT_BOOTSTRAP_INCREMENTS")

    seed_payload = {
        "snapshot_id": snapshot_id,
        "bars": clean[-41:],
        "horizon_steps": horizon_steps,
        "frame_ms": frame_ms,
        "simulations": simulations,
        "model": "EMPIRICAL_BOOTSTRAP_OHLC_PATH_EXTREMA_V1",
    }
    encoded = json.dumps(seed_payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    seed = int.from_bytes(hashlib.sha256(encoded).digest()[:8], "big")
    rng = random.Random(seed)
    seed_sha256 = hashlib.sha256(encoded).hexdigest()

    last_close = float(clean[-1]["close"])
    highs: list[float] = []
    lows: list[float] = []
    high_steps: list[float] = []
    low_steps: list[float] = []
    path_prices_by_step: list[list[float]] = [[] for _ in range(horizon_steps)]
    high_before_low = low_before_high = same_step = 0

    for _ in range(simulations):
        price = last_close
        path_high = -math.inf
        path_low = math.inf
        high_step = low_step = 0
        for step in range(1, horizon_steps + 1):
            ret, upper, lower = samples[rng.randrange(len(samples))]
            price *= math.exp(ret)
            path_prices_by_step[step - 1].append(price)
            future_high = price * math.exp(upper)
            future_low = price * math.exp(-lower)
            if future_high > path_high:
                path_high, high_step = future_high, step
            if future_low < path_low:
                path_low, low_step = future_low, step
        highs.append(path_high)
        lows.append(path_low)
        high_steps.append(float(high_step))
        low_steps.append(float(low_step))
        if high_step < low_step:
            high_before_low += 1
        elif low_step < high_step:
            low_before_high += 1
        else:
            same_step += 1

    probabilities = (0.05, 0.25, 0.50, 0.75, 0.95)
    def summarize(prices: list[float], steps: list[float]) -> dict[str, Any]:
        price_q = {f"q{int(p * 100):02d}": _quantile(prices, p) for p in probabilities}
        step_q = {f"q{int(p * 100):02d}": _quantile(steps, p) for p in probabilities}
        time_ms_q = {key: int(round(value * frame_ms)) for key, value in step_q.items()}
        event_time_q = {
            key: int(clean[-1]["ts"] + frame_ms + offset)
            for key, offset in time_ms_q.items()
        }
        return {
            "price_quantiles": price_q,
            "time_to_extreme_bars_quantiles": step_q,
            "time_to_extreme_ms_quantiles": time_ms_q,
            "estimated_event_time_ms_quantiles": event_time_q,
        }

    origin_close = int(clean[-1]["ts"] + frame_ms)
    forecast_path_points = []
    for step, simulated_prices in enumerate(path_prices_by_step, start=1):
        forecast_path_points.append({
            "step": step,
            "event_time_ms": origin_close + (step - 1) * frame_ms,
            "price_quantiles": {
                f"q{int(p * 100):02d}": _quantile(simulated_prices, p)
                for p in probabilities
            },
        })
    checkpoint_points = [{
        "point_id": "A",
        "point_role": "CURRENT_PRICE_REFERENCE",
        "step": 0,
        "event_time_ms": origin_close,
        "price_quantiles": {f"q{int(p * 100):02d}": float(clean[-1]["close"]) for p in probabilities},
        "scenario_status": "OBSERVED_ORIGIN_NOT_A_FUTURE_PREDICTION",
    }]
    future_checkpoint_steps = sorted(set(
        round(index * horizon_steps / 5) for index in range(1, 6)
    ))
    for label, step in zip("BCDEF", future_checkpoint_steps):
        point = forecast_path_points[step - 1]
        checkpoint_points.append({
            "point_id": label,
            "point_role": "CHRONOLOGICAL_FORECAST_WAYPOINT",
            "step": step,
            "event_time_ms": point["event_time_ms"],
            "price_quantiles": point["price_quantiles"],
            "scenario_status": "BASELINE_PATH_ONLY_NO_SCENARIO_APPROVAL",
        })
    return {
        "model": "EMPIRICAL_BOOTSTRAP_OHLC_PATH_EXTREMA_V1",
        "estimand": "MAXIMUM_FUTURE_HIGH_AND_MINIMUM_FUTURE_LOW_WITHIN_FIXED_HORIZON",
        "price_basis": "RESAMPLED_OHLC_HIGH_LOW_NOT_CONFIRMED_REVERSAL",
        "forecast_origin_close_ts_ms": origin_close,
        "horizon_steps": horizon_steps,
        "horizon_duration_ms": horizon_steps * frame_ms,
        "simulation_count": simulations,
        "simulation_seed_sha256": seed_sha256,
        "historical_increment_count": len(samples),
        "future_high": summarize(highs, high_steps),
        "future_low": summarize(lows, low_steps),
        "forecast_path_points": forecast_path_points,
        "checkpoint_points_A_to_F": checkpoint_points,
        "simulated_extrema_order_frequency": {
            "high_before_low_fraction": high_before_low / simulations,
            "low_before_high_fraction": low_before_high / simulations,
            "same_bar_fraction": same_step / simulations,
            "interpretation": "SIMULATION_FREQUENCY_NOT_CALIBRATED_EVENT_PROBABILITY",
        },
        "assumptions": [
            "historical OHLC increment tuples are exchangeable within the sampled window",
            "future increments are resampled independently with replacement",
            "within-bar return and wick association is preserved by tuple resampling",
            "path dependence, volatility clustering and regime transitions are not modelled",
        ],
        "calibration_status": "NOT_CALIBRATED",
        "scientific_status": "RESEARCH_BASELINE_NOT_VALIDATED",
        "oos_status": "NOT_RUN",
        "economic_status": "NOT_TESTED",
        "probability_claim": False,
        "execution_enabled": False,
    }
