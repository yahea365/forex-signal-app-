"""Finite-sample nonlinear market diagnostics for ELIA QUANT.

Permutation entropy and a nearest-neighbour divergence slope are exploratory
proxies, not proof of deterministic chaos and not calibrated trade filters.
They are deliberately advisory until walk-forward evidence validates thresholds.
"""
from __future__ import annotations

from itertools import permutations
from math import isfinite, log, sqrt
from statistics import mean
from typing import Any

VERSION = "nonlinear-diagnostics-v1"
MIN_BARS = 120


def _returns(snapshot: dict[str, Any], symbol: str, timeframe: str = "M15") -> list[float]:
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get(timeframe))
    if not isinstance(raw, list):
        return []
    by_ts: dict[int, float] = {}
    for row in raw:
        try:
            ts = int(row.get("ts", row.get("timestamp")))
            close = float(row["close"])
            if ts > 0 and isfinite(close) and close > 0:
                by_ts[ts] = close
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
            continue
    ordered = sorted(by_ts.items())
    # Only use a contiguous tail; never bridge missing intraday candles.
    tail: list[tuple[int, float]] = []
    step = 900_000 if timeframe == "M15" else 3_600_000 if timeframe == "H1" else 300_000
    for item in reversed(ordered):
        if tail and not (0 < tail[-1][0] - item[0] <= step * 1.05):
            break
        tail.append(item)
    tail.reverse()
    closes = [x[1] for x in tail]
    return [log(closes[i] / closes[i-1]) for i in range(1, len(closes))]


def permutation_entropy(values: list[float], order: int = 4, delay: int = 1) -> float | None:
    """Normalized Bandt-Pompe permutation entropy in [0,1]."""
    if order < 3 or delay < 1:
        raise ValueError("invalid permutation entropy parameters")
    span = (order - 1) * delay + 1
    if len(values) < max(40, span * 5):
        return None
    counts: dict[tuple[int, ...], int] = {}
    for i in range(len(values) - span + 1):
        window = values[i:i + span:delay]
        pattern = tuple(sorted(range(order), key=lambda j: (window[j], j)))
        counts[pattern] = counts.get(pattern, 0) + 1
    total = sum(counts.values())
    if total <= 0:
        return None
    entropy = -sum((n / total) * log(n / total) for n in counts.values())
    return entropy / log(24)  # order=4 => 4! possible ordinal patterns


def _embed(values: list[float], dimension: int = 3, delay: int = 1) -> list[tuple[float, ...]]:
    span = (dimension - 1) * delay + 1
    return [tuple(values[i + j * delay] for j in range(dimension))
            for i in range(max(0, len(values) - span + 1))]


def lyapunov_divergence_proxy(values: list[float], *, dimension: int = 3,
                               theiler: int = 8, max_points: int = 240) -> float | None:
    """Estimate a short-horizon neighbour-divergence slope.

    This is explicitly a finite-sample proxy, not a publication-grade largest
    Lyapunov exponent. Returns None when there are too few independent pairs.
    """
    embedded = _embed(values, dimension)
    if len(embedded) < 70:
        return None
    stride = max(1, len(embedded) // max_points)
    points = embedded[::stride][-max_points:]
    if len(points) < 60:
        return None
    trajectories: list[list[float]] = []
    max_h = min(5, len(points) // 8)
    for i, a in enumerate(points[:-max_h]):
        best_j, best_d = -1, float("inf")
        for j, b in enumerate(points[:-max_h]):
            if abs(i - j) <= max(2, theiler // stride):
                continue
            d = sqrt(sum((x-y)**2 for x, y in zip(a, b)))
            if 1e-12 < d < best_d:
                best_d, best_j = d, j
        if best_j < 0:
            continue
        path = []
        for h in range(max_h):
            aa, bb = points[i+h], points[best_j+h]
            d = sqrt(sum((x-y)**2 for x, y in zip(aa, bb)))
            if d > 1e-12:
                path.append(log(d))
        if len(path) >= 3:
            trajectories.append(path)
    if len(trajectories) < 20:
        return None
    usable = min(map(len, trajectories))
    means = [mean(path[h] for path in trajectories) for h in range(usable)]
    xm = mean(range(usable))
    ym = mean(means)
    den = sum((h-xm)**2 for h in range(usable))
    return sum((h-xm)*(y-ym) for h, y in enumerate(means)) / den if den else None


def analyze_predictability(snapshot: dict[str, Any], symbol: str,
                           timeframe: str = "M15") -> dict[str, Any]:
    values = _returns(snapshot, symbol, timeframe)
    if len(values) < MIN_BARS:
        return {"state": "UNKNOWN", "usable_returns": len(values),
                "reason": f"حداقل {MIN_BARS} بازده پیوسته لازم است.",
                "trade_gate": "NOT_APPLIED", "version": VERSION}
    entropy = permutation_entropy(values[-600:])
    lyap = lyapunov_divergence_proxy(values[-600:])
    if entropy is None or lyap is None:
        state = "INSUFFICIENT_NONLINEAR_SAMPLE"
    elif entropy >= 0.92 and lyap > 0.05:
        state = "LOW_PREDICTABILITY_WATCH"
    elif entropy >= 0.88 or lyap > 0.12:
        state = "ELEVATED_UNCERTAINTY"
    else:
        state = "NO_STRONG_CHAOS_WARNING"
    return {
        "state": state, "usable_returns": len(values),
        "permutation_entropy_0_1": round(entropy, 4) if entropy is not None else None,
        "lyapunov_divergence_slope_proxy": round(lyap, 5) if lyap is not None else None,
        "lyapunov_method": "nearest-neighbour finite-sample divergence proxy; not a validated largest exponent",
        "thresholds": {"entropy_watch": 0.92, "entropy_elevated": 0.88,
                       "divergence_watch": 0.05, "divergence_elevated": 0.12},
        "trade_gate": "ADVISORY_ONLY_NOT_CONNECTED",
        "reason": "این سنجه‌ها تا اعتبارسنجی walk-forward فقط هشدار پژوهشی‌اند و سیگنال را مسدود یا تأیید نمی‌کنند.",
        "version": VERSION,
    }
