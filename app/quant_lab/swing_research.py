"""ELIA QUANT swing-core research diagnostics.

Pure-Python, research-only components:
- causal three-state Gaussian HMM volatility-regime diagnostics;
- triple-barrier outcome labels for historical candidate signals;
- chronological, purged meta-label dataset construction.

This module never creates, removes, edits, or authorizes baseline signals.
No broker execution or live trade gating is implemented here.
"""
from __future__ import annotations

from math import exp, isfinite, log, sqrt
from typing import Any

MODEL_VERSION = "elia-quant-swing-shadow-v1"
REGIMES = ("LOW_VOL", "NORMAL_VOL", "HIGH_VOL")


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _clean_bars(rows: Any) -> list[dict[str, float]]:
    if not isinstance(rows, list):
        return []
    by_ts: dict[int, dict[str, float]] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("complete") is False:
            continue
        try:
            ts = int(row.get("ts", row.get("timestamp")))
            o, h, low, c = (_number(row[k], float("nan")) for k in ("open", "high", "low", "close"))
            if ts <= 0 or not all(isfinite(x) and x > 0 for x in (o, h, low, c)):
                continue
            if low > min(o, c) or h < max(o, c) or low > h:
                continue
            by_ts[ts] = {"ts": float(ts), "open": o, "high": h, "low": low, "close": c}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return [by_ts[key] for key in sorted(by_ts)]


def _returns(bars: list[dict[str, float]]) -> list[float]:
    return [log(bars[i]["close"] / bars[i - 1]["close"])
            for i in range(1, len(bars)) if bars[i - 1]["close"] > 0]


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _variance(values: list[float], center: float | None = None) -> float:
    if not values:
        return 1e-8
    mu = _mean(values) if center is None else center
    return max(1e-8, sum((x - mu) ** 2 for x in values) / len(values))


def _gaussian_pdf(x: float, mu: float, variance: float) -> float:
    variance = max(variance, 1e-8)
    exponent = -0.5 * (x - mu) ** 2 / variance
    return max(1e-300, exp(max(-690.0, exponent)) / sqrt(2.0 * 3.141592653589793 * variance))


def fit_volatility_hmm(observations: list[float], max_iter: int = 30) -> dict[str, Any]:
    """Fit a 3-state diagonal Gaussian HMM using scaled Baum-Welch.

    Observations should be log absolute returns. State identities are assigned
    after fitting by ascending emission mean, yielding low/normal/high volatility.
    """
    obs = [float(x) for x in observations if isfinite(float(x))]
    n = len(obs)
    if n < 45:
        return {"state": "WAIT", "reason": "حداقل ۴۵ مشاهده برای HMM لازم است.",
                "observations": n, "model_version": MODEL_VERSION}
    ordered = sorted(obs)
    means = [ordered[int((n - 1) * q)] for q in (0.20, 0.55, 0.90)]
    global_var = _variance(obs)
    variances = [global_var, global_var, global_var]
    transition = [[0.90, 0.05, 0.05], [0.05, 0.90, 0.05], [0.05, 0.05, 0.90]]
    initial = [1.0 / 3.0] * 3

    for _ in range(max(1, min(int(max_iter), 60))):
        emissions = [[_gaussian_pdf(x, means[s], variances[s]) for s in range(3)] for x in obs]
        alpha = [[0.0] * 3 for _ in range(n)]
        scales = [0.0] * n
        for s in range(3):
            alpha[0][s] = initial[s] * emissions[0][s]
        scales[0] = max(sum(alpha[0]), 1e-300)
        alpha[0] = [x / scales[0] for x in alpha[0]]
        for t in range(1, n):
            for s in range(3):
                alpha[t][s] = emissions[t][s] * sum(alpha[t - 1][p] * transition[p][s] for p in range(3))
            scales[t] = max(sum(alpha[t]), 1e-300)
            alpha[t] = [x / scales[t] for x in alpha[t]]

        beta = [[1.0] * 3 for _ in range(n)]
        for t in range(n - 2, -1, -1):
            for s in range(3):
                beta[t][s] = sum(transition[s][j] * emissions[t + 1][j] * beta[t + 1][j]
                                 for j in range(3)) / scales[t + 1]

        gamma = []
        for t in range(n):
            row = [alpha[t][s] * beta[t][s] for s in range(3)]
            total = max(sum(row), 1e-300)
            gamma.append([x / total for x in row])

        new_initial = gamma[0][:]
        new_means, new_variances = [], []
        for s in range(3):
            weight = max(sum(row[s] for row in gamma), 1e-12)
            mu = sum(gamma[t][s] * obs[t] for t in range(n)) / weight
            var = sum(gamma[t][s] * (obs[t] - mu) ** 2 for t in range(n)) / weight
            new_means.append(mu)
            new_variances.append(max(var, 1e-7))

        new_transition = [[0.0] * 3 for _ in range(3)]
        for i in range(3):
            denom = 0.0
            numer = [0.0] * 3
            for t in range(n - 1):
                denom += gamma[t][i]
                for j in range(3):
                    numer[j] += (alpha[t][i] * transition[i][j] *
                                 emissions[t + 1][j] * beta[t + 1][j])
            total = sum(numer)
            if total <= 1e-300 or denom <= 1e-12:
                new_transition[i] = transition[i][:]
            else:
                new_transition[i] = [max(x / total, 1e-6) for x in numer]
                row_total = sum(new_transition[i])
                new_transition[i] = [x / row_total for x in new_transition[i]]
        means, variances, transition, initial = new_means, new_variances, new_transition, new_initial

    # Re-filter using final parameters to return a causal posterior for the last observation.
    emissions = [[_gaussian_pdf(x, means[s], variances[s]) for s in range(3)] for x in obs]
    posterior = [initial[s] * emissions[0][s] for s in range(3)]
    total = max(sum(posterior), 1e-300)
    posterior = [x / total for x in posterior]
    for t in range(1, n):
        posterior = [emissions[t][s] * sum(posterior[p] * transition[p][s] for p in range(3))
                     for s in range(3)]
        total = max(sum(posterior), 1e-300)
        posterior = [x / total for x in posterior]

    order = sorted(range(3), key=lambda s: means[s])
    probabilities = {REGIMES[i]: round(posterior[state], 6) for i, state in enumerate(order)}
    dominant = max(probabilities, key=probabilities.get)
    return {
        "state": "READY", "model": "GaussianHMM-3-state",
        "model_version": MODEL_VERSION, "observations": n,
        "volatility_regime": dominant, "probabilities": probabilities,
        "emission_log_abs_return_means": {
            REGIMES[i]: round(means[state], 6) for i, state in enumerate(order)
        },
        "training": "UNSUPERVISED_DIAGNOSTIC_ONLY",
    }


def _atr(bars: list[dict[str, float]], end: int, period: int = 14) -> float:
    start = max(1, end - period + 1)
    true_ranges = []
    for i in range(start, end + 1):
        previous = bars[i - 1]["close"]
        true_ranges.append(max(bars[i]["high"] - bars[i]["low"],
                               abs(bars[i]["high"] - previous),
                               abs(bars[i]["low"] - previous)))
    return _mean(true_ranges)


def triple_barrier_label(
    rows: Any, signal_index: int, direction: str, *,
    pt_atr: float = 2.0, sl_atr: float = 1.5,
    max_holding_bars: int = 15, round_trip_cost: float = 0.0,
) -> dict[str, Any]:
    """Label one historical signal; entry is next bar open.

    If both barriers trade within one OHLC bar, outcome is AMBIGUOUS and must
    be excluded from supervised fitting rather than assuming a favorable order.
    """
    bars = _clean_bars(rows)
    side = 1 if str(direction).upper() == "BUY" else -1 if str(direction).upper() == "SELL" else 0
    if side == 0 or signal_index < 14 or signal_index + 1 >= len(bars):
        return {"label": "UNAVAILABLE", "reason": "signal_index_or_direction_invalid"}
    entry_index = signal_index + 1
    entry = bars[entry_index]["open"]
    atr = _atr(bars, signal_index)
    if entry <= 0 or atr <= 0 or not isfinite(atr):
        return {"label": "UNAVAILABLE", "reason": "invalid_entry_or_atr"}
    target = entry + side * pt_atr * atr
    stop = entry - side * sl_atr * atr
    last_index = min(len(bars) - 1, entry_index + max(1, int(max_holding_bars)) - 1)
    for index in range(entry_index, last_index + 1):
        bar = bars[index]
        if side > 0:
            hit_target, hit_stop = bar["high"] >= target, bar["low"] <= stop
        else:
            hit_target, hit_stop = bar["low"] <= target, bar["high"] >= stop
        if hit_target and hit_stop:
            return {"label": "AMBIGUOUS", "entry": entry, "target": target, "stop": stop,
                    "entry_index": entry_index, "exit_index": index,
                    "reason": "both_barriers_touched_inside_same_OHLC_bar"}
        if hit_target:
            return {"label": "POSITIVE", "barrier": "TAKE_PROFIT", "entry": entry,
                    "exit": target, "net_return": round(side * (target - entry) / entry - round_trip_cost, 8),
                    "entry_index": entry_index, "exit_index": index}
        if hit_stop:
            return {"label": "NEGATIVE", "barrier": "STOP_LOSS", "entry": entry,
                    "exit": stop, "net_return": round(side * (stop - entry) / entry - round_trip_cost, 8),
                    "entry_index": entry_index, "exit_index": index}
    exit_price = bars[last_index]["close"]
    net_return = side * (exit_price - entry) / entry - max(0.0, round_trip_cost)
    return {"label": "POSITIVE" if net_return > 0 else "NEGATIVE" if net_return < 0 else "NEUTRAL",
            "barrier": "TIME", "entry": entry, "exit": exit_price,
            "net_return": round(net_return, 8), "entry_index": entry_index,
            "exit_index": last_index}


def build_meta_label_dataset(
    rows: Any, candidates: list[dict[str, Any]], *,
    pt_atr: float = 2.0, sl_atr: float = 1.5,
    max_holding_bars: int = 15, round_trip_cost: float = 0.0,
) -> dict[str, Any]:
    """Create causal features and triple-barrier meta-labels for historical candidates.

    Candidate keys: signal_index, direction, confidence. Features use bars up
    to signal_index only; future bars are read solely by the labeler.
    """
    bars = _clean_bars(rows)
    returns = _returns(bars)
    samples = []
    skipped: dict[str, int] = {}
    for candidate in candidates if isinstance(candidates, list) else []:
        try:
            index = int(candidate["signal_index"])
            direction = str(candidate["direction"]).upper()
            confidence = max(0.0, min(1.0, _number(candidate.get("confidence"))))
        except (KeyError, TypeError, ValueError, OverflowError):
            skipped["INVALID_CANDIDATE"] = skipped.get("INVALID_CANDIDATE", 0) + 1
            continue
        if index < 30 or index + 1 >= len(bars):
            skipped["INSUFFICIENT_HISTORY_OR_FUTURE"] = skipped.get("INSUFFICIENT_HISTORY_OR_FUTURE", 0) + 1
            continue
        prefix = bars[:index + 1]
        prefix_returns = _returns(prefix)
        if len(prefix_returns) < 20:
            skipped["INSUFFICIENT_FEATURE_HISTORY"] = skipped.get("INSUFFICIENT_FEATURE_HISTORY", 0) + 1
            continue
        recent = prefix_returns[-20:]
        volatility = sqrt(_variance(recent))
        path = sum(abs(x) for x in recent)
        efficiency = abs(sum(recent)) / max(path, 1e-12)
        momentum = sum(recent)
        hmm_obs = [log(max(abs(x), 1e-8)) for x in prefix_returns[-240:]]
        hmm = fit_volatility_hmm(hmm_obs)
        if hmm.get("state") != "READY":
            skipped["HMM_NOT_READY"] = skipped.get("HMM_NOT_READY", 0) + 1
            continue
        label = triple_barrier_label(
            bars, index, direction, pt_atr=pt_atr, sl_atr=sl_atr,
            max_holding_bars=max_holding_bars, round_trip_cost=round_trip_cost,
        )
        if label.get("label") in ("AMBIGUOUS", "UNAVAILABLE"):
            skipped[label["label"]] = skipped.get(label["label"], 0) + 1
            continue
        probs = hmm["probabilities"]
        features = [
            confidence, 1.0 if direction == "BUY" else -1.0,
            momentum, volatility, efficiency,
            probs["LOW_VOL"], probs["NORMAL_VOL"], probs["HIGH_VOL"],
        ]
        samples.append({
            "signal_index": index, "features": [round(x, 8) for x in features],
            "label": 1 if label["label"] == "POSITIVE" else 0,
            "outcome": label["label"], "net_return": label.get("net_return"),
            "barrier": label.get("barrier"),
        })
    labels = [x["label"] for x in samples]
    return {
        "state": "DATASET_READY" if len(samples) >= 30 and len(set(labels)) == 2 else "INSUFFICIENT_SAMPLES",
        "model_version": MODEL_VERSION, "samples": len(samples),
        "positive": sum(labels), "negative": len(labels) - sum(labels),
        "feature_names": ["base_confidence", "direction", "momentum_20",
                          "volatility_20", "trend_efficiency_20",
                          "hmm_low_vol", "hmm_normal_vol", "hmm_high_vol"],
        "rows": samples, "skipped": skipped,
        "training_status": "NOT_TRAINED",
        "execution_enabled": False, "can_block_or_modify_signals": False,
    }


def evaluate_swing_shadow(analysis: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    """Attach current H1/H4 regime diagnostics without scoring or gating signals."""
    results = {}
    root = snapshot.get("bars") if isinstance(snapshot.get("bars"), dict) else {}
    for symbol in ("EURUSD", "GBPUSD"):
        symbol_bars = root.get(symbol) if isinstance(root.get(symbol), dict) else {}
        h1 = _clean_bars(symbol_bars.get("H1"))
        h4 = _clean_bars(symbol_bars.get("H4"))
        chosen = h4 if len(h4) >= 45 else h1
        rs = _returns(chosen)
        hmm = fit_volatility_hmm([log(max(abs(x), 1e-8)) for x in rs[-240:]])
        trend_returns = rs[-20:]
        trend_sum = sum(trend_returns)
        trend = "UP" if trend_sum > 0.001 else "DOWN" if trend_sum < -0.001 else "NEUTRAL"
        results[symbol] = {
            "state": "READY" if hmm.get("state") == "READY" else "WAIT",
            "timeframe": "H4" if chosen is h4 else "H1",
            "usable_bars": len(chosen), "trend_context": trend,
            "hmm": hmm, "meta_label_model": "NOT_TRAINED",
            "triple_barrier_dataset": "REQUIRES_HISTORICAL_BASE_SIGNAL_CANDIDATES",
            "can_block_or_modify_signals": False,
        }
    return {
        "state": "SHADOW_DIAGNOSTICS",
        "model_version": MODEL_VERSION,
        "symbols": results,
        "baseline_signals_modified": False,
        "execution_enabled": False,
        "warning": "HMM فقط تشخیص رژیم آزمایشی است؛ Meta-Label تا تهیه برچسب تاریخی و آموزش/اعتبارسنجی فعال نیست.",
    }
