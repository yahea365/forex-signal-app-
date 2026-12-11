"""Numerical market features for ELIA QUANT. Diagnostics only; never a trade vote."""
from __future__ import annotations

from math import cos, exp, isfinite, log, pi, sin, sqrt
from typing import Any


def _clean(values: list[float]) -> list[float]:
    out = [float(v) for v in values]
    if any(not isfinite(v) for v in out):
        raise ValueError("prices must be finite")
    return out


def derivatives(closes: list[float]) -> dict[str, float]:
    x = _clean(closes)
    if len(x) < 3:
        return {"velocity": 0.0, "acceleration": 0.0}
    v = x[-1] - x[-2]
    return {"velocity": round(v, 10), "acceleration": round(v - (x[-2] - x[-3]), 10)}


def cumulative_momentum(closes: list[float], window: int = 20) -> float:
    x = _clean(closes)
    if window < 1:
        raise ValueError("window must be positive")
    if len(x) < window + 1:
        return 0.0
    return round(x[-1] - x[-window-1], 10)


def kalman_velocity(closes: list[float], q: float = 1e-6, r: float = 1e-4) -> dict[str, float]:
    """Two-state constant-velocity Kalman filter; q/r are scale-relative."""
    x = _clean(closes)
    if not x:
        return {"price": 0.0, "velocity": 0.0}
    if q <= 0 or r <= 0:
        raise ValueError("q and r must be positive")
    if len(x) < 5:
        return {"price": round(x[-1], 10), "velocity": 0.0}
    level, velocity = x[0], 0.0
    p00, p01, p10, p11 = 1.0, 0.0, 0.0, 1.0
    for z in x:
        pred_level, pred_velocity = level + velocity, velocity
        a00 = p00 + p01 + p10 + p11 + q
        a01 = p01 + p11
        a10 = p10 + p11
        a11 = p11 + q * 10.0
        innovation = z - pred_level
        s = a00 + r
        k0, k1 = a00 / s, a10 / s
        level = pred_level + k0 * innovation
        velocity = pred_velocity + k1 * innovation
        # Joseph-form simplification for H=[1,0], using predicted covariance.
        n00 = (1.0 - k0) * a00
        n01 = (1.0 - k0) * a01
        n10 = a10 - k1 * a00
        n11 = a11 - k1 * a01
        p00, p01, p10, p11 = n00, n01, n10, n11
    return {"price": round(level, 10), "velocity": round(velocity, 10)}


def hurst_exponent(closes: list[float], max_lag: int = 40) -> float | None:
    x = _clean(closes)
    if max_lag < 8 or len(x) < max_lag * 2:
        return None
    points = []
    for lag in range(4, min(max_lag, len(x) // 2)):
        ratios = []
        for start in range(0, len(x) - lag + 1, lag):
            chunk = x[start:start + lag]
            mean = sum(chunk) / lag
            run = 0.0
            lo = hi = 0.0
            for value in chunk:
                run += value - mean
                lo, hi = min(lo, run), max(hi, run)
            sd = sqrt(sum((v - mean) ** 2 for v in chunk) / lag)
            if sd > 1e-15 and hi > lo:
                ratios.append((hi - lo) / sd)
        if ratios:
            points.append((log(lag), log(sum(ratios) / len(ratios))))
    if len(points) < 4:
        return None
    mx = sum(p[0] for p in points) / len(points)
    my = sum(p[1] for p in points) / len(points)
    den = sum((p[0] - mx) ** 2 for p in points)
    if den <= 1e-15:
        return None
    slope = sum((a - mx) * (b - my) for a, b in points) / den
    return round(max(0.0, min(1.0, slope)), 3)


def entropy(closes: list[float], bins: int = 10) -> float | None:
    x = _clean(closes)
    if bins < 2 or len(x) < 20:
        return None
    returns = [(x[i] / x[i-1] - 1.0) for i in range(1, len(x)) if x[i-1] > 0]
    if len(returns) < 10:
        return None
    low, high = min(returns), max(returns)
    if high - low <= 1e-15:
        return 0.0
    width = (high - low) / bins
    counts = [0] * bins
    for value in returns:
        counts[min(int((value - low) / width), bins - 1)] += 1
    total = len(returns)
    h = -sum((c / total) * log(c / total) for c in counts if c)
    return round(h / log(bins), 3)


def dominant_cycle(closes: list[float], max_period: int = 60) -> dict[str, Any] | None:
    x = _clean(closes)
    n = len(x)
    if max_period < 5 or n < 3 * max_period:
        return None
    mean = sum(x) / n
    centered = [v - mean for v in x]
    total = sum(v * v for v in centered) / n
    if total <= 1e-20:
        return None
    best_period, best_power = 0, 0.0
    for period in range(5, min(max_period, n // 3) + 1):
        omega = 2.0 * pi / period
        real = sum(v * cos(omega * i) for i, v in enumerate(centered))
        imag = sum(v * sin(omega * i) for i, v in enumerate(centered))
        power = (real * real + imag * imag) / (n * n)
        if power > best_power:
            best_period, best_power = period, power
    if not best_period:
        return None
    return {"period_bars": best_period, "strength": round(best_power / total, 3)}


def enrich(closes: list[float]) -> dict[str, Any]:
    x = _clean(closes)
    h = hurst_exponent(x)
    e = entropy(x)
    if h is None:
        hurst_state = "INSUFFICIENT_DATA"
    elif h > 0.55:
        hurst_state = "PERSISTENCE_TREND_TENDENCY"
    elif h < 0.45:
        hurst_state = "MEAN_REVERSION_TENDENCY"
    else:
        hurst_state = "NEAR_RANDOM_WALK"
    entropy_state = ("INSUFFICIENT_DATA" if e is None else
                     "HIGH_NOISE" if e >= 0.85 else
                     "LOWER_ENTROPY_NOT_A_DIRECTIONAL_EDGE" if e < 0.70 else "MODERATE_NOISE")
    return {
        "state": "DIAGNOSTIC_ONLY",
        "derivatives": derivatives(x),
        "cumulative_momentum_20": cumulative_momentum(x, 20),
        "kalman": kalman_velocity(x),
        "hurst": h,
        "hurst_interpretation": hurst_state,
        "entropy": e,
        "entropy_interpretation": entropy_state,
        "dominant_cycle": dominant_cycle(x),
        "trade_vote": False,
        "execution_enabled": False,
    }
