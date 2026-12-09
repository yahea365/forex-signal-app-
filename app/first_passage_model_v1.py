"""Research-only first-passage analogue model for ELIA Trade.

The model separates (1) whether price reaches an upper barrier first,
(2) whether it reaches a lower barrier first, and (3) neither within horizon.
Training examples are strictly historical and their full outcome window must
end before the prediction timestamp (purged by horizon bars).

This is NOT a calibrated probability model until walk-forward calibration is
completed on broker-matched Bid/Ask data. It does not create trade entries.
"""
from __future__ import annotations

from math import isfinite, sqrt
from statistics import median
from typing import Any, Sequence


def _rows(bars: Sequence[Any]):
    out = []
    for b in bars:
        try:
            o, h, lo, c = map(float, (b.open, b.high, b.low, b.close))
        except (AttributeError, TypeError, ValueError):
            return None
        if not all(isfinite(x) and x > 0 for x in (o, h, lo, c)):
            return None
        if h < max(o, c, lo) or lo > min(o, c, h):
            return None
        out.append((o, h, lo, c))
    return out


def _atr(rows, end, period):
    if end < period + 1:
        return 0.0
    tr = []
    for i in range(end-period, end):
        prev, cur = rows[i-1][3], rows[i]
        tr.append(max(cur[1]-cur[2], abs(cur[1]-prev), abs(cur[2]-prev)))
    return sum(tr) / len(tr)


def _features(rows, end, atr_period=14):
    """Features known at close of end-1; no future or current incomplete bar."""
    if end < max(atr_period + 2, 30):
        return None
    sample = rows[:end]
    closes = [r[3] for r in sample]
    atr = _atr(rows, end, atr_period)
    if atr <= 0:
        return None
    ret = lambda n: (closes[-1] / closes[-1-n] - 1.0) if closes[-1-n] else 0.0
    w = closes[-25:]
    path = sum(abs(b-a) for a, b in zip(w, w[1:]))
    efficiency = abs(w[-1]-w[0]) / path if path else 0.0
    recent_atrs = [_atr(rows, j, atr_period)
                   for j in range(max(atr_period+1, end-50), end+1)]
    valid_atrs = [x for x in recent_atrs if x > 0]
    vol_ratio = atr / median(valid_atrs) if valid_atrs else 1.0
    # ATR-normalized momentum prevents price-scale dependence.
    return (ret(3) * closes[-1] / atr,
            ret(12) * closes[-1] / atr,
            ret(24) * closes[-1] / atr,
            efficiency,
            min(4.0, max(0.1, vol_ratio)))


def _label(rows, start, horizon, atr, barrier_atr):
    entry = rows[start-1][3]
    upper, lower = entry + atr*barrier_atr, entry - atr*barrier_atr
    for j in range(start, min(len(rows), start+horizon)):
        hit_up = rows[j][1] >= upper
        hit_down = rows[j][2] <= lower
        if hit_up and hit_down:
            # OHLC cannot reveal intrabar ordering: mark ambiguous, exclude.
            return None
        if hit_up:
            return 1
        if hit_down:
            return -1
    return 0


def _wilson(successes, n, z=1.96):
    if n <= 0:
        return (0.0, 1.0)
    p = successes/n
    den = 1 + z*z/n
    center = (p + z*z/(2*n))/den
    half = z*sqrt((p*(1-p)+z*z/(4*n))/n)/den
    return (max(0.0, center-half), min(1.0, center+half))


def first_passage_forecast(
    bars: Sequence[Any], *, horizon_bars: int = 24,
    barrier_atr: float = 1.0, atr_period: int = 14,
    lookback_samples: int = 1200, neighbors: int = 80,
    min_neighbors: int = 25, embargo_bars: int | None = None,
) -> dict:
    """Estimate analogue-conditioned first-passage frequencies.

    Historical analogues are selected by distance in a small interpretable
    feature space. Each training label's complete horizon must finish before
    the current forecast bar; default embargo equals horizon_bars.
    """
    if horizon_bars < 2 or barrier_atr <= 0 or atr_period < 2:
        raise ValueError("Invalid horizon/barrier/ATR parameters")
    if neighbors < 1 or min_neighbors < 1 or lookback_samples < min_neighbors:
        raise ValueError("Invalid sample parameters")
    embargo = horizon_bars if embargo_bars is None else embargo_bars
    if embargo < horizon_bars:
        raise ValueError("embargo_bars must be >= horizon_bars")
    rows = _rows(bars)
    minimum = max(atr_period + 35, horizon_bars + atr_period + 35)
    if rows is None or len(rows) < minimum:
        return {"state":"UNKNOWN","reason":"INSUFFICIENT_OR_INVALID_BARS",
                "calibrated":False,"trade_signal":False}
    now = len(rows)-1
    current = _features(rows, now+1, atr_period)
    current_atr = _atr(rows, now+1, atr_period)
    if current is None or current_atr <= 0:
        return {"state":"UNKNOWN","reason":"FEATURES_UNAVAILABLE",
                "calibrated":False,"trade_signal":False}

    # For a sample at index t, its entry is close[t], its future begins t+1.
    # Require t + horizon < now - embargo + 1: no label overlaps current time.
    latest_start = now - embargo - horizon_bars
    earliest = max(atr_period+35, latest_start-lookback_samples)
    pool = []
    for t in range(earliest, latest_start+1):
        f = _features(rows, t+1, atr_period)
        a = _atr(rows, t+1, atr_period)
        if f is None or a <= 0:
            continue
        label = _label(rows, t+1, horizon_bars, a, barrier_atr)
        if label is None:
            continue
        # Fixed, documented scales; no fitting on future data.
        scales = (2.0, 4.0, 0.5, 0.5, 0.75)
        dist = sum(((x-y)/s)**2 for x,y,s in zip(current,f,scales))**0.5
        pool.append((dist,label))
    pool.sort(key=lambda x:x[0])
    selected = pool[:neighbors]
    if len(selected) < min_neighbors:
        return {"state":"LOW_SAMPLE","reason":"NOT_ENOUGH_PURGED_ANALOGUES",
                "analogue_count":len(selected),"available_count":len(pool),
                "calibrated":False,"trade_signal":False}
    counts = {1:0,-1:0,0:0}
    for _, label in selected:
        counts[label] += 1
    n = len(selected)
    # Jeffreys/Laplace-style smoothing prevents zero-frequency certainty.
    probs = {1:(counts[1]+1)/(n+3), -1:(counts[-1]+1)/(n+3),
             0:(counts[0]+1)/(n+3)}
    nearest_distance = sum(x[0] for x in selected)/n
    direction = "UP_FIRST" if probs[1] > probs[-1] and probs[1] > probs[0] else (
        "DOWN_FIRST" if probs[-1] > probs[1] and probs[-1] > probs[0] else "NO_CLEAR_EDGE")
    return {
        "state":"ANALOGUE_FORECAST_READY",
        "horizon_bars":horizon_bars,"barrier_atr":barrier_atr,
        "current_atr":round(current_atr,8),
        "probability_estimates":{"upper_first":round(probs[1],4),
                                 "lower_first":round(probs[-1],4),
                                 "neither":round(probs[0],4)},
        "raw_counts":{"upper_first":counts[1],"lower_first":counts[-1],
                      "neither":counts[0]},
        "upper_first_wilson_95":tuple(round(x,4) for x in _wilson(counts[1],n)),
        "lower_first_wilson_95":tuple(round(x,4) for x in _wilson(counts[-1],n)),
        "analogue_count":n,"average_distance":round(nearest_distance,4),
        "directional_read":direction,
        "training_window_samples":len(pool),
        "embargo_bars":embargo,
        "calibrated":False,
        "warning":"Empirical analogue frequencies only; not calibrated probabilities or a trade signal.",
        "trade_signal":False,
    }
