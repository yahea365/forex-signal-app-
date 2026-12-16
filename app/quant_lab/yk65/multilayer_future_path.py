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
    "D1": {"layer": "MAJOR_WAVE", "label": "موج بزرگ روزانه", "frame_ms": 86_400_000, "steps": 5},
    "H4": {"layer": "MEDIUM_WAVE", "label": "موج متوسط چهار‌ساعته", "frame_ms": 14_400_000, "steps": 18},
    "M15": {"layer": "WAVELET", "label": "موجک ۱۵ دقیقه‌ای", "frame_ms": 900_000, "steps": 16},
    "M5": {"layer": "WAVELET", "label": "موجک ۵ دقیقه‌ای", "frame_ms": 300_000, "steps": 24},
}
SIMULATIONS = 512


def _clean_bars(rows: Any, minimum: int = 60,
                frame_ms: int | None = None,
                received_at_ms: int | None = None) -> list[dict[str, float | int]]:
    if (not isinstance(rows, list) or len(rows) < minimum
            or not isinstance(frame_ms, int) or frame_ms <= 0
            or not isinstance(received_at_ms, int) or isinstance(received_at_ms, bool)
            or received_at_ms <= 0):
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
        # Candle ts is the opening time; only admit bars whose full interval
        # ended before the shared snapshot receive time.
        if ts + frame_ms > received_at_ms or row.get("complete") is False:
            return []
        if any(not isinstance(v, (int, float)) or isinstance(v, bool)
               or not math.isfinite(v) or v <= 0 for v in values):
            return []
        op, hi, lo, cl = map(float, values)
        if lo > min(op, cl) or hi < max(op, cl) or lo > hi:
            return []
        if previous_ts > 0 and frame_ms is not None:
            gap_ms = ts - previous_ts
            # Ordinary intraday gaps must not silently become one forecast step.
            # Long closures (weekends/market holidays) are retained as closures.
            if frame_ms < gap_ms <= 12 * 60 * 60 * 1000 and gap_ms > 2 * frame_ms:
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
                snapshot_id: str | None,
                received_at_ms: int | None) -> dict[str, Any]:
    spec = FRAMES[frame]
    bars = _clean_bars(rows, frame_ms=spec["frame_ms"],
                       received_at_ms=received_at_ms)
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

    # Candidate bends are extracted from the forecast median curve only.
    # They are path-shape candidates, not confirmed future reversals.
    median = [last] + [float(p["q50"]) for p in points]
    atr = _atr(bars)
    turns = []
    for i in range(1, len(median) - 1):
        left, mid, right = median[i - 1], median[i], median[i + 1]
        delta = min(abs(mid - left), abs(right - mid))
        if delta < max(atr * 0.08, last * 1e-7):
            continue
        kind = "PROJECTED_HIGH_CANDIDATE" if mid >= left and mid > right else (
            "PROJECTED_LOW_CANDIDATE" if mid <= left and mid < right else None)
        if kind:
            turns.append({
                "step": i,
                "price_q50": mid,
                "event_time_ms": origin_ms + (i - 1) * spec["frame_ms"],
                "candidate_type": kind,
                "status": "UNCONFIRMED_FORECAST_PATH_BEND",
            })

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
        "forecast_origin_ms": origin_ms, "frame_duration_ms": spec["frame_ms"],
        "horizon_bars": spec["steps"], "horizon_duration_ms": spec["steps"] * spec["frame_ms"],
        "simulation_count": SIMULATIONS, "seed_sha256": seed_hash,
        "model": "EMPIRICAL_BLOCK_BOOTSTRAP_OHLC_RETURN_PATH_V1",
        "historical_bars": [
            {"ts": int(bar["ts"]), "close": float(bar["close"]),
             "high": float(bar["high"]), "low": float(bar["low"])}
            for bar in bars[-48:]
        ],
        "points": points, "turning_candidates": turns,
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
    received_at_ms = snapshot.get("received_at_ms")
    layers = [_path_layer(symbol_bars.get(frame), frame, snapshot.get("snapshot_id"),
                          received_at_ms)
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
