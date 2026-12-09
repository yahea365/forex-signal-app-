"""Small research-only Gaussian HMM for FX volatility/trend regimes.

This module classifies market regime only. It does not generate trade signals,
claim calibrated probabilities, or execute orders.
"""
from __future__ import annotations

from math import exp, isfinite, log, pi, sqrt
from statistics import mean, pstdev
from typing import Sequence

_STATES = 3
_MIN_RETURNS = 80
_VARIANCE_FLOOR = 0.05


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    pos = (len(ordered) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def _normalize(values: list[float]) -> list[float]:
    total = sum(values)
    if total <= 1e-300 or not isfinite(total):
        return [1.0 / len(values)] * len(values)
    return [max(0.0, x / total) for x in values]


def _observations(returns: list[float]) -> tuple[list[list[float]], list[float]]:
    # Eight-bar absolute momentum and mean absolute return separate quiet,
    # directional and high-volatility conditions without using future data.
    raw: list[list[float]] = []
    signed_momentum: list[float] = []
    for end in range(7, len(returns)):
        window = returns[end - 7:end + 1]
        raw.append([abs(sum(window)), sum(abs(x) for x in window) / 8.0])
        signed_momentum.append(sum(window))
    means = [mean(row[j] for row in raw) for j in range(2)]
    scales = [pstdev(row[j] for row in raw) for j in range(2)]
    scales = [x if x > 1e-12 else 1.0 for x in scales]
    standardized = [[(row[j] - means[j]) / scales[j] for j in range(2)] for row in raw]
    return standardized, signed_momentum


def _emissions(obs: list[list[float]], means: list[list[float]],
               variances: list[list[float]]) -> list[list[float]]:
    result = []
    for row in obs:
        logs = []
        for state in range(_STATES):
            value = 0.0
            for dim in range(2):
                var = max(_VARIANCE_FLOOR, variances[state][dim])
                delta = row[dim] - means[state][dim]
                value += -0.5 * (log(2.0 * pi * var) + delta * delta / var)
            logs.append(value)
        peak = max(logs)
        result.append([exp(max(-60.0, value - peak)) for value in logs])
    return result


def _forward_backward(emission: list[list[float]], initial: list[float],
                      transition: list[list[float]]):
    count = len(emission)
    scales = [1.0] * count
    alpha = [[0.0] * _STATES for _ in range(count)]
    alpha[0] = _normalize([initial[s] * emission[0][s] for s in range(_STATES)])
    for t in range(1, count):
        raw = [
            emission[t][j] * sum(alpha[t - 1][i] * transition[i][j]
                                 for i in range(_STATES))
            for j in range(_STATES)
        ]
        scales[t] = max(sum(raw), 1e-300)
        alpha[t] = _normalize(raw)

    beta = [[1.0] * _STATES for _ in range(count)]
    for t in range(count - 2, -1, -1):
        for i in range(_STATES):
            beta[t][i] = sum(
                transition[i][j] * emission[t + 1][j] * beta[t + 1][j]
                for j in range(_STATES)
            ) / max(scales[t + 1], 1e-300)

    gamma = []
    for t in range(count):
        gamma.append(_normalize([alpha[t][s] * beta[t][s] for s in range(_STATES)]))

    xi_sum = [[0.0] * _STATES for _ in range(_STATES)]
    for t in range(count - 1):
        raw = [[
            alpha[t][i] * transition[i][j] * emission[t + 1][j] * beta[t + 1][j]
            for j in range(_STATES)
        ] for i in range(_STATES)]
        denom = sum(sum(row) for row in raw)
        if denom > 1e-300:
            for i in range(_STATES):
                for j in range(_STATES):
                    xi_sum[i][j] += raw[i][j] / denom
    return alpha, gamma, xi_sum


def infer_regime(returns: Sequence[float], *, iterations: int = 18) -> dict:
    """Infer RANGE/TREND/STRESS posterior from past M15 log returns."""
    clean = [float(x) for x in returns if isfinite(float(x))]
    if len(clean) < _MIN_RETURNS:
        return {
            "state": "UNKNOWN",
            "probabilities": {"RANGE": None, "TREND": None, "STRESS": None},
            "direction": "NEUTRAL",
            "samples": len(clean),
            "model": "diagonal_gaussian_hmm_v1",
            "reason": f"حداقل {_MIN_RETURNS} بازده پیوسته برای برآورد رژیم لازم است.",
            "execution_enabled": False,
        }

    clean = clean[-600:]
    obs, signed_momentum = _observations(clean)
    abs_momentum = [row[0] for row in obs]
    volatility = [row[1] for row in obs]

    means = [
        [_quantile(abs_momentum, 0.25), _quantile(volatility, 0.25)],
        [_quantile(abs_momentum, 0.75), _quantile(volatility, 0.55)],
        [_quantile(abs_momentum, 0.55), _quantile(volatility, 0.90)],
    ]
    variances = [[0.8, 0.8] for _ in range(_STATES)]
    initial = [1.0 / _STATES] * _STATES
    transition = [
        [0.90 if i == j else 0.05 for j in range(_STATES)]
        for i in range(_STATES)
    ]

    for _ in range(max(1, min(int(iterations), 40))):
        emission = _emissions(obs, means, variances)
        _, gamma, xi_sum = _forward_backward(emission, initial, transition)
        initial = _normalize([gamma[0][s] + 0.05 for s in range(_STATES)])

        for i in range(_STATES):
            row = [xi_sum[i][j] + (4.0 if i == j else 0.5) for j in range(_STATES)]
            transition[i] = _normalize(row)

        for state in range(_STATES):
            weight = sum(gamma[t][state] for t in range(len(obs)))
            if weight <= 1e-8:
                continue
            for dim in range(2):
                mu = sum(gamma[t][state] * obs[t][dim] for t in range(len(obs))) / weight
                var = sum(gamma[t][state] * (obs[t][dim] - mu) ** 2
                          for t in range(len(obs))) / weight
                means[state][dim] = mu
                variances[state][dim] = max(_VARIANCE_FLOOR, var)

    emission = _emissions(obs, means, variances)
    alpha, _, _ = _forward_backward(emission, initial, transition)
    posterior = alpha[-1]

    stress_index = max(range(_STATES), key=lambda s: means[s][1])
    remaining = [s for s in range(_STATES) if s != stress_index]
    trend_index = max(remaining, key=lambda s: means[s][0])
    range_index = next(s for s in remaining if s != trend_index)
    probabilities = {
        "RANGE": posterior[range_index],
        "TREND": posterior[trend_index],
        "STRESS": posterior[stress_index],
    }
    state = max(probabilities, key=probabilities.get)
    recent_momentum = signed_momentum[-1] if signed_momentum else 0.0
    direction = "NEUTRAL"
    if state == "TREND" and abs(recent_momentum) > 1e-12:
        direction = "UP" if recent_momentum > 0 else "DOWN"

    return {
        "state": state,
        "probabilities": {key: round(value, 6) for key, value in probabilities.items()},
        "direction": direction,
        "confidence": round(max(probabilities.values()), 6),
        "samples": len(obs),
        "model": "diagonal_gaussian_hmm_v1",
        "training": "unsupervised_em_filtered_posterior",
        "execution_enabled": False,
    }
