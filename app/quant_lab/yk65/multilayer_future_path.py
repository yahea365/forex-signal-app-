"""Causal multi-layer future-path research map for YK65.

D1 = major waves, H4 = medium waves, and M15/M5 = sub-30-minute wavelets.
All projections are empirical-bootstrap research baselines, not calibrated
probabilities, confirmed pivots, synthetic market candles, or trade instructions.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from typing import Any

FRAMES = {
    "D1": {"layer": "MAJOR_WAVE", "label": "موج بزرگ روزانه", "frame_ms": 86_400_000, "steps": 5, "min_swing_atr": 0.75},
    "H4": {"layer": "MEDIUM_WAVE", "label": "موج متوسط چهار‌ساعته", "frame_ms": 14_400_000, "steps": 18, "min_swing_atr": 0.65},
    "M15": {"layer": "WAVELET", "label": "موجک ۱۵ دقیقه‌ای", "frame_ms": 900_000, "steps": 16, "min_swing_atr": 0.50},
    "M5": {"layer": "WAVELET", "label": "موجک ۵ دقیقه‌ای", "frame_ms": 300_000, "steps": 24, "min_swing_atr": 0.50},
}
SIMULATIONS = 512


def _clean_bars(rows: Any, minimum: int = 60) -> list[dict[str, float | int]]:
    if not isinstance(rows, list) or len(rows) < minimum:
        return []
    clean = []
    previous_ts = -1
    for row in rows:
        if not isinstance(row, dict):
            return []
        ts = row.get("ts")
        values = [row.get(k) for k in ("open", "high", "low", "close")]
        if not isinstance(ts, int) or isinstance(ts, bool) or ts <= previous_ts:
            return []
        if row.get("complete") is False:
            return []
        if any(not isinstance(v, (int, float)) or isinstance(v, bool)
               or not math.isfinite(v) or v <= 0 for v in values):
            return []
        op, hi, lo, cl = map(float, values)
        if lo > min(op, cl) or hi < max(op, cl) or lo > hi:
            return []
        clean.append({"ts": ts, "open": op, "high": hi, "low": lo, "close": cl})
        previous_ts = ts
    return clean


def _quantile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    pos = (len(ordered) - 1) * p
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return float(ordered[lo])
    weight = pos - lo
    return float(ordered[lo] * (1 - weight) + ordered[hi] * weight)


def _atr(bars: list[dict[str, float | int]], period: int = 14) -> float:
    true_ranges = []
    for i, bar in enumerate(bars):
        prev = float(bars[i - 1]["close"]) if i else float(bar["close"])
        true_ranges.append(max(float(bar["high"]) - float(bar["low"]),
                               abs(float(bar["high"]) - prev),
                               abs(float(bar["low"]) - prev)))
    return sum(true_ranges[-period:]) / min(period, len(true_ranges))


def _path_layer(rows: list[dict[str, float | int]], frame: str,
                snapshot_id: str | None) -> dict[str, Any]:
    spec = FRAMES[frame]
    bars = _clean_bars(rows)
    if not bars:
        return {"frame": frame, "layer": spec["layer"], "label": spec["label"],
                "state": "WAIT", "reason": "INSUFFICIENT_VALID_CLOSED_BARS",
                "points": [], "turning_candidates": [], "support_resistance": []}

    increments = []
    for prev, cur in zip(bars[:-1], bars[1:]):
        ret = math.log(float(cur["close"]) / float(prev["close"]))
        upper = math.log(float(cur["high"]) / float(cur["close"]))
        lower = math.log(float(cur["close"]) / float(cur["low"]))
        if not all(math.isfinite(x) for x in (ret, upper, lower)) or upper < 0 or lower < 0:
            return {"frame": frame, "layer": spec["layer"], "label": spec["label"],
                    "state": "WAIT", "reason": "INVALID_OHLC_INCREMENT",
                    "points": [], "turning_candidates": [], "support_resistance": []}
        increments.append((ret, upper, lower))

    seed_doc = {"snapshot_id": snapshot_id, "frame": frame, "last_bars": bars[-60:],
                "steps": spec["steps"], "simulations": SIMULATIONS,
                "model": "YK65_BLOCK_BOOTSTRAP_PATH_V1"}
    seed_bytes = json.dumps(seed_doc, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    seed_hash = hashlib.sha256(seed_bytes).hexdigest()
    rng = random.Random(int(seed_hash[:16], 16))
    last = float(bars[-1]["close"])
    trajectories: list[list[float]] = []
    block_size = 3 if frame in ("M15", "M5") else 2
    for _ in range(SIMULATIONS):
        price = last
        trajectory = []
        cursor = rng.randrange(len(increments))
        while len(trajectory) < spec["steps"]:
            for offset in range(block_size):
                ret, _upper, _lower = increments[(cursor + offset) % len(increments)]
                price *= math.exp(ret)
                trajectory.append(price)
                if len(trajectory) >= spec["steps"]:
                    break
            cursor = rng.randrange(len(increments))
        trajectories.append(trajectory)

    origin_ms = int(bars[-1]["ts"]) + spec["frame_ms"]
    points = []
    for step_index in range(spec["steps"]):
        values = [path[step_index] for path in trajectories]
        points.append({
            "step": step_index + 1,
            "bars_ahead": step_index + 1,
            "event_time_ms": origin_ms + step_index * spec["frame_ms"],
            "q05": _quantile(values, 0.05),
            "q25": _quantile(values, 0.25),
            "q50": _quantile(values, 0.50),
            "q75": _quantile(values, 0.75),
            "q95": _quantile(values, 0.95),
        })

    # Only volatility-scaled swings are promoted to visible wave pivots.
    # Tiny bar-to-bar wiggles remain in the quantile path but are not labeled
    # as independent waves. Thresholds differ by timeframe, not fixed pips.
    median = [last] + [float(p["q50"]) for p in points]
    atr = _atr(bars)
    min_swing_atr = float(spec["min_swing_atr"])
    min_swing_price = max(atr * min_swing_atr, last * 1e-7)
    min_swing_pips = min_swing_price / 0.0001  # EURUSD and GBPUSD pip size
    turns = []
    accepted_pivot = {"index": 0, "price": last, "kind": "ORIGIN"}
    candidates = []
    for i in range(1, len(median) - 1):
        left, mid, right = median[i - 1], median[i], median[i + 1]
        kind = ("PROJECTED_HIGH_CANDIDATE" if mid >= left and mid > right else
                "PROJECTED_LOW_CANDIDATE" if mid <= left and mid < right else None)
        if kind:
            candidates.append({"index": i, "price": mid, "kind": kind})
    for candidate in candidates:
        delta = candidate["price"] - accepted_pivot["price"]
        same_direction = (
            accepted_pivot["kind"] == candidate["kind"]
            or accepted_pivot["kind"] == "ORIGIN"
        )
        if same_direction:
            if abs(delta) > min_swing_price and (
                not turns or abs(delta) > abs(turns[-1]["price_q50"] - accepted_pivot["price"])
            ):
                turns.append({
                    "step": candidate["index"],
                    "price_q50": candidate["price"],
                    "event_time_ms": origin_ms + (candidate["index"] - 1) * spec["frame_ms"],
                    "candidate_type": candidate["kind"],
                    "swing_from_price": accepted_pivot["price"],
                    "swing_size_price": abs(delta),
                    "swing_size_pips": abs(delta) / 0.0001,
                    "swing_size_atr": abs(delta) / atr if atr > 0 else None,
                    "minimum_swing_atr": min_swing_atr,
                    "status": "UNCONFIRMED_FORECAST_PATH_BEND",
                })
                accepted_pivot = candidate
        elif abs(delta) >= min_swing_price:
            turns.append({
                "step": candidate["index"],
                "price_q50": candidate["price"],
                "event_time_ms": origin_ms + (candidate["index"] - 1) * spec["frame_ms"],
                "candidate_type": candidate["kind"],
                "swing_from_price": accepted_pivot["price"],
                "swing_size_price": abs(delta),
                "swing_size_pips": abs(delta) / 0.0001,
                "swing_size_atr": abs(delta) / atr if atr > 0 else None,
                "minimum_swing_atr": min_swing_atr,
                "status": "UNCONFIRMED_FORECAST_PATH_BEND",
            })
            accepted_pivot = candidate

    max_excursion = max(abs(value - last) for value in median[1:])
    wave_status = ("SIGNIFICANT_MOVE_ABOVE_TIMEFRAME_THRESHOLD"
                   if max_excursion >= min_swing_price
                   else "BELOW_MINIMUM_WAVE_THRESHOLD")

    # Historical reference zones are built only from completed past bars.
    # Cluster highs/lows using a volatility-scaled tolerance.
    tolerance = max(atr * 0.20, last * 1e-7)
    refs = []
    for field, kind in (("high", "RESISTANCE_REFERENCE"), ("low", "SUPPORT_REFERENCE")):
        values = [float(b[field]) for b in bars[-60:]]
        clusters: list[list[float]] = []
        for value in values:
            target = next((c for c in clusters if abs(sum(c) / len(c) - value) <= tolerance), None)
            if target is None:
                clusters.append([value])
            else:
                target.append(value)
        for cluster in clusters:
            if len(cluster) >= 2:
                center = sum(cluster) / len(cluster)
                refs.append({"kind": kind, "lower": center - tolerance,
                             "upper": center + tolerance, "touch_count": len(cluster),
                             "source": "PAST_COMPLETED_BAR_CLUSTER_NOT_FUTURE_CERTAINTY"})
    refs.sort(key=lambda x: (x["lower"], x["kind"]))
    interactions = []
    for point in points:
        band_low, band_high = float(point["q05"]), float(point["q95"])
        for zone in refs:
            if band_high >= float(zone["lower"]) and band_low <= float(zone["upper"]):
                interactions.append({
                    "step": point["step"],
                    "event_time_ms": point["event_time_ms"],
                    "price_q50": point["q50"],
                    "zone_kind": zone["kind"],
                    "zone_lower": zone["lower"],
                    "zone_upper": zone["upper"],
                    "touch_status": "FORECAST_ENVELOPE_OVERLAPS_HISTORICAL_REFERENCE_ZONE",
                    "reaction_status": "UNRESOLVED_REQUIRES_FUTURE_COMPLETED_BAR_EVIDENCE",
                })
    return {
        "frame": frame, "layer": spec["layer"], "label": spec["label"],
        "state": "RESEARCH_BASELINE_READY", "last_observed_close": last,
        "last_observed_bar_ts_ms": int(bars[-1]["ts"]),
        "forecast_origin_ms": origin_ms, "frame_duration_ms": spec["frame_ms"],\n        "atr_price": atr, "min_swing_atr": min_swing_atr,\n        "min_swing_price": min_swing_price, "min_swing_pips": min_swing_pips,\n        "wave_status": wave_status,
        "horizon_bars": spec["steps"], "horizon_duration_ms": spec["steps"] * spec["frame_ms"],
        "simulation_count": SIMULATIONS, "seed_sha256": seed_hash,
        "model": "EMPIRICAL_BLOCK_BOOTSTRAP_OHLC_RETURN_PATH_V1",
        "points": points, "turning_candidates": turns,\n        "wave_filter": "ATR_SCALED_TIMEFRAME_MINIMUM_SWING",
        "support_resistance": refs, "forecast_interactions": interactions,
        "assumptions": [
            "past completed OHLC return increments are resampled in short contiguous blocks",
            "future regime transitions and market path dependence are not fully represented",
            "quantiles are uncalibrated research intervals, not event probabilities",
            "turning candidates are bends in the simulated median path, not confirmed pivots",
        ],
        "calibration_status": "NOT_CALIBRATED",
        "oos_status": "NOT_RUN",
        "economic_cost_status": "NOT_TESTED",
        "probability_claim": False,
        "execution_enabled": False,
        "read_only": True,
    }


def build_multilayer_future_path(snapshot: dict[str, Any] | None,
                                 symbol: str) -> dict[str, Any]:
    """Build D1 major, H4 medium, and strictly sub-30-minute M15/M5 wavelet layers."""
    if symbol not in ("EURUSD", "GBPUSD") or not isinstance(snapshot, dict):
        return {"state": "WAIT", "reason": "INVALID_SYMBOL_OR_SNAPSHOT",
                "symbol": symbol, "layers": [], "execution_enabled": False}
    root = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    symbol_bars = root.get(symbol) if isinstance(root.get(symbol), dict) else {}
    layers = [_path_layer(symbol_bars.get(frame), frame, snapshot.get("snapshot_id"))
              for frame in ("D1", "H4", "M15", "M5")]
    ready = [x for x in layers if x["state"] == "RESEARCH_BASELINE_READY"]
    return {
        "module": "YK65",
        "model": "YK65_MULTI_LAYER_STAIRCASE_PATH_V1",
        "symbol": symbol,
        "snapshot_id": snapshot.get("snapshot_id"),
        "state": "RESEARCH_BASELINE_READY" if len(ready) == len(FRAMES) else "PARTIAL_DATA",
        "hierarchy": [
            {"frame": "D1", "layer": "MAJOR_WAVE", "parent": None},
            {"frame": "H4", "layer": "MEDIUM_WAVE", "parent": "D1"},
            {"frame": "M15", "layer": "WAVELET", "parent": "H4", "duration_rule": "STRICTLY_UNDER_30_MINUTES"},
            {"frame": "M5", "layer": "WAVELET", "parent": "H4", "duration_rule": "STRICTLY_UNDER_30_MINUTES"},
        ],
        "layers": layers,
        "path_semantics": "QUANTILE_PRICE_PATH_NOT_SYNTHETIC_OHLC_CANDLES",
        "correction_and_continuation": {
            "status": "SCENARIO_FRAMEWORK_ONLY",
            "rules": [
                "a support/resistance touch is not automatically a reversal",
                "continuation requires fresh completed-bar evidence after the reaction",
                "a break invalidates the prior level scenario and triggers a new forecast version",
                "pullbacks may be shallow, medium, deep, or a full structural reversal",
            ],
        },
        "scientific_status": "RESEARCH_BASELINE_NOT_VALIDATED",
        "calibration_status": "NOT_CALIBRATED",
        "oos_status": "NOT_RUN",
        "economic_cost_status": "NOT_TESTED",
        "execution_enabled": False,
        "read_only": True,
    }
