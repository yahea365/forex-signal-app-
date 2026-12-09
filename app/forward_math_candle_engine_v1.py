"""Forward-looking mathematical + candle-structure diagnostics for Elia Trade.

Research-only: consumes CLOSED OHLC bars, never submits orders, and never
claims calibrated probabilities. Derivatives are smoothed finite differences
of ATR-normalized log-price; the pressure integral is a discrete signed
candle-pressure accumulation. A pullback watch is distinct from confirmation.
"""
from __future__ import annotations

from math import isfinite, log, sqrt
import random
from statistics import median
from typing import Any, Sequence


def _rows(bars: Sequence[Any]) -> list[tuple[float, float, float, float]] | None:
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


def _atr(rows: list[tuple[float, float, float, float]], period: int = 14) -> float:
    if len(rows) < period + 1:
        return 0.0
    tr = []
    for i in range(len(rows) - period, len(rows)):
        prev_close = rows[i - 1][3]
        _, h, lo, _ = rows[i]
        tr.append(max(h - lo, abs(h - prev_close), abs(lo - prev_close)))
    return sum(tr) / len(tr)


def _slope(values: Sequence[float]) -> float:
    n = len(values)
    if n < 3:
        return 0.0
    xm = (n - 1) / 2
    ym = sum(values) / n
    den = sum((i - xm) ** 2 for i in range(n))
    return sum((i - xm) * (v - ym) for i, v in enumerate(values)) / den if den else 0.0


def _candle(row: tuple[float, float, float, float]) -> dict:
    o, h, lo, c = row
    span = max(h - lo, 1e-12)
    body = abs(c - o)
    upper = h - max(o, c)
    lower = min(o, c) - lo
    return {
        "body_to_range": body / span,
        "upper_wick_to_range": upper / span,
        "lower_wick_to_range": lower / span,
        "close_location": (c - lo) / span,
        "signed_pressure": ((2.0 * (c - lo) / span) - 1.0) * (body / span),
        "bullish": c > o,
        "bearish": c < o,
    }


def _unknown(reason: str) -> dict:
    return {
        "state": "UNKNOWN", "bias": "WAIT", "watch": False,
        "confirmed": False, "probability_claim": False,
        "trade_signal": False, "reason": reason,
    }


def analyze_forward_math_candles(
    bars: Sequence[Any], *, atr_period: int = 14,
    impulse_window: int = 12, pressure_window: int = 8,
    pivot_window: int = 24,
) -> dict:
    """Analyze the latest closed bars for impulse exhaustion and pullback onset.

    No fixed Fibonacci/retracement percentage is used. Pullback size is
    expressed in ATR units and compared with recent realized range. Confirmation
    requires a separate closed-candle structural trigger.
    """
    if atr_period < 3 or impulse_window < 6 or pressure_window < 3 or pivot_window < 8:
        raise ValueError("Invalid analysis windows")
    rows = _rows(bars)
    minimum = max(atr_period + 3, impulse_window + 3, pressure_window + 2, pivot_window + 2)
    if rows is None or len(rows) < minimum:
        return _unknown("INSUFFICIENT_OR_INVALID_CLOSED_BARS")

    atr = _atr(rows, atr_period)
    prior_atr = _atr(rows[:-1], atr_period)
    if atr <= 0 or prior_atr <= 0:
        return _unknown("ATR_UNAVAILABLE")

    closes = [r[3] for r in rows]
    # Log-price slope and curvature are finite-difference estimates, smoothed
    # over separate windows and normalized by ATR to compare price scales.
    short_log = [log(x) for x in closes[-6:]]
    medium_log = [log(x) for x in closes[-impulse_window:]]
    prior_log = [log(x) for x in closes[-impulse_window-4:-4]]
    slope_short = _slope(short_log) * closes[-1] / atr
    slope_medium = _slope(medium_log) * closes[-1] / atr
    slope_prior = _slope(prior_log) * closes[-1] / atr
    acceleration = slope_short - slope_prior
    curvature = slope_short - slope_medium

    # Discrete integral of signed candle pressure: positive = close-location/body
    # pressure toward highs; negative = pressure toward lows.
    candle_metrics = [_candle(x) for x in rows[-pressure_window:]]
    pressure_integral = sum(x["signed_pressure"] for x in candle_metrics) / sqrt(pressure_window)
    pressure_recent = sum(x["signed_pressure"] for x in candle_metrics[-3:]) / 3.0
    last = _candle(rows[-1])
    prev = rows[-2]

    # Identify the preceding impulse using a closed-bar window; do not include
    # the current candle when measuring the pre-pullback extreme.
    prior = rows[-impulse_window-1:-1]
    prior_closes = [x[3] for x in prior]
    impulse_delta = prior_closes[-1] - prior_closes[0]
    impulse_atr = impulse_delta / atr
    impulse_dir = 1 if impulse_atr > 0 else -1 if impulse_atr < 0 else 0

    # Current retracement from the impulse extreme, dynamically scaled by ATR.
    if impulse_dir > 0:
        extreme = max(x[1] for x in prior)
        retrace = max(0.0, extreme - rows[-1][3])
        opposite_pressure = pressure_recent < 0
        weakening = slope_short < slope_medium or acceleration < 0
        reversal_candle = last["bearish"] and last["close_location"] < 0.42
        trigger = rows[-1][3] < min(prev[2], prev[0])
        bias = "SELL"
    elif impulse_dir < 0:
        extreme = min(x[2] for x in prior)
        retrace = max(0.0, rows[-1][3] - extreme)
        opposite_pressure = pressure_recent > 0
        weakening = slope_short > slope_medium or acceleration > 0
        reversal_candle = last["bullish"] and last["close_location"] > 0.58
        trigger = rows[-1][3] > max(prev[1], prev[0])
        bias = "BUY"
    else:
        extreme, retrace = rows[-1][3], 0.0
        opposite_pressure = weakening = reversal_candle = trigger = False
        bias = "WAIT"

    retrace_atr = retrace / atr
    # Adaptive threshold from current ATR relative to recent ATR and candle
    # ranges; it expands in noisy regimes and contracts in quiet regimes.
    recent_ranges = [x[1] - x[2] for x in rows[-8:-1]]
    range_scale = median(recent_ranges) if recent_ranges else atr
    adaptive_threshold = max(0.30 * atr, 0.45 * range_scale)
    pullback_started = (abs(impulse_atr) >= 1.25 and retrace >= adaptive_threshold
                        and weakening and opposite_pressure)
    # A separate trigger candle must close through the preceding candle's
    # relevant structure. A wick alone is only WATCH, never confirmation.
    confirmed = pullback_started and reversal_candle and trigger

    # Nearby prior range levels are descriptive context, not guaranteed S/R.
    ref = rows[-pivot_window-1:-1]
    support = min(x[2] for x in ref)
    resistance = max(x[1] for x in ref)
    distance_to_support_atr = (rows[-1][3] - support) / atr
    distance_to_resistance_atr = (resistance - rows[-1][3]) / atr

    if confirmed:
        state = "PULLBACK_CONFIRMED"
    elif pullback_started:
        state = "PULLBACK_WATCH"
    elif abs(impulse_atr) >= 1.25 and weakening:
        state = "IMPULSE_EXHAUSTION_WATCH"
    else:
        state = "NO_CONFIRMED_PULLBACK"

    return {
        "state": state,
        "bias": bias if confirmed else "WAIT",
        "watch": bool(pullback_started or (abs(impulse_atr) >= 1.25 and weakening)),
        "confirmed": bool(confirmed),
        "trade_signal": False,
        "probability_claim": False,
        "math": {
            "slope_short_atr_per_bar": round(slope_short, 5),
            "slope_medium_atr_per_bar": round(slope_medium, 5),
            "acceleration_atr_per_bar2": round(acceleration, 5),
            "curvature_atr_per_bar2": round(curvature, 5),
            "pressure_integral": round(pressure_integral, 5),
            "recent_pressure": round(pressure_recent, 5),
        },
        "candle": {k: round(v, 4) if isinstance(v, float) else v for k, v in last.items()},
        "impulse": {
            "direction": "UP" if impulse_dir > 0 else "DOWN" if impulse_dir < 0 else "FLAT",
            "net_move_atr": round(impulse_atr, 4),
            "extreme": round(extreme, 8),
            "pullback_distance_atr": round(retrace_atr, 4),
            "adaptive_minimum_atr": round(adaptive_threshold / atr, 4),
            "weakening": bool(weakening),
            "opposite_pressure": bool(opposite_pressure),
        },
        "levels": {
            "reference_support": round(support, 8),
            "reference_resistance": round(resistance, 8),
            "distance_to_support_atr": round(distance_to_support_atr, 4),
            "distance_to_resistance_atr": round(distance_to_resistance_atr, 4),
        },
        "confirmation": {
            "reversal_candle": bool(reversal_candle),
            "closed_structure_break": bool(trigger),
            "requires_next_closed_bar": not bool(confirmed),
        },
        "atr": round(atr, 8),
        "reason": (
            "PULLBACK_CONFIRMED_BY_CLOSED_CANDLE_STRUCTURE"
            if confirmed else
            "PULLBACK_EARLY_WARNING_NEEDS_SEPARATE_CLOSED_BAR_CONFIRMATION"
            if pullback_started else
            "IMPULSE_WEAKENING_ONLY_NO_PULLBACK_CONFIRMATION"
            if state == "IMPULSE_EXHAUSTION_WATCH" else
            "NO_OBJECTIVE_PULLBACK_EVIDENCE"
        ),
    }



def forecast_first_passage(bars, *, horizons=(6, 12, 24), barrier_atr=1.0, simulations=4000):
    """Monte-Carlo future barrier scenarios; model frequencies are not calibrated probabilities."""
    rows = _rows(bars)
    if rows is None or len(rows) < 80:
        return {"state": "UNKNOWN", "reason": "INSUFFICIENT_OR_INVALID_CLOSED_BARS", "probability_claim": False, "trade_signal": False}
    if barrier_atr <= 0 or simulations < 500 or not horizons or any(int(h) <= 0 for h in horizons):
        raise ValueError("Invalid first-passage configuration")
    atr = _atr(rows, 14)
    if atr <= 0:
        return {"state": "UNKNOWN", "reason": "ATR_UNAVAILABLE", "probability_claim": False, "trade_signal": False}
    closes = [r[3] for r in rows]
    returns = [log(closes[i] / closes[i-1]) for i in range(max(1, len(closes)-121), len(closes))]
    if len(returns) < 60:
        return {"state": "UNKNOWN", "reason": "INSUFFICIENT_RETURN_SAMPLE", "probability_claim": False, "trade_signal": False}
    raw_mu = sum(returns) / len(returns)
    sigma = sqrt(sum((x-raw_mu)**2 for x in returns) / max(1, len(returns)-1))
    cap = 3.0 * sigma
    clipped = [max(-cap, min(cap, x)) for x in returns]
    clipped_mean = sum(clipped) / len(clipped)
    mu = clipped_mean * 0.50
    sigma = max(sqrt(sum((x-clipped_mean)**2 for x in clipped) / max(1, len(clipped)-1)), 1e-8)
    barrier = log(1.0 + barrier_atr * atr / closes[-1])
    rng = random.Random(1729)
    output = {}
    for horizon in horizons:
        up = down = neither = up_steps = down_steps = 0
        for _ in range(simulations):
            pos = 0.0
            hit = 0
            for step in range(1, int(horizon)+1):
                pos += mu + sigma * rng.gauss(0.0, 1.0)
                if pos >= barrier:
                    up += 1; up_steps += step; hit = 1; break
                if pos <= -barrier:
                    down += 1; down_steps += step; hit = -1; break
            if hit == 0: neither += 1
        output[str(int(horizon))] = {
            "bars": int(horizon),
            "upper_first_pct": round(100.0*up/simulations, 2),
            "lower_first_pct": round(100.0*down/simulations, 2),
            "neither_hit_pct": round(100.0*neither/simulations, 2),
            "mean_bars_to_upper": round(up_steps/up, 2) if up else None,
            "mean_bars_to_lower": round(down_steps/down, 2) if down else None,
            "barrier_distance_atr": round(barrier_atr, 3),
        }
    return {"state":"SCENARIO_ESTIMATE", "model":"SHRUNKEN_DRIFT_DIFFUSION_MONTE_CARLO",
            "model_implied_not_calibrated":True, "probability_claim":False, "trade_signal":False,
            "assumptions":"local drift/volatility; Gaussian log-return increments; symmetric ATR barriers",
            "estimated_drift_log_per_bar":round(mu, 8), "estimated_volatility_log_per_bar":round(sigma, 8),
            "simulations_per_horizon":simulations, "horizons":output}

def analyze_multitimeframe_forward_math(
    m5: Sequence[Any], m15: Sequence[Any], h1: Sequence[Any],
) -> dict:
    """Return separate M5/M15/H1 diagnostics and cautious cross-timeframe context."""
    parts = {
        "M5": analyze_forward_math_candles(m5),
        "M15": analyze_forward_math_candles(m15),
        "H1": analyze_forward_math_candles(h1),
    }
    confirmed = [k for k, v in parts.items() if v.get("confirmed")]
    watches = [k for k, v in parts.items() if v.get("watch")]
    if len(confirmed) >= 2:
        consensus = "MULTITIMEFRAME_CONFIRMATION"
    elif confirmed or len(watches) >= 2:
        consensus = "DEVELOPING_SETUP"
    else:
        consensus = "NO_CONSENSUS"
    return {
        "state": consensus,
        "first_passage_m5": forecast_first_passage(m5),
        "timeframes": parts,
        "confirmed_timeframes": confirmed,
        "watch_timeframes": watches,
        "probability_claim": False,
        "trade_signal": False,
        "note": "Research diagnostic only; not connected to production signal approval.",
    }
