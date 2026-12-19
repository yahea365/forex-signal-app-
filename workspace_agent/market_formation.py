"""Market formation and wave-state research features.

This module describes price-derived pressure, persistence, acceleration,
exhaustion, rejection and event clustering. It does NOT observe global FX order
flow and does NOT claim that candle-derived proxies identify market-maker intent.
All outputs are exploratory features, not trading signals.
"""
from __future__ import annotations

from math import isfinite
from typing import Any, Sequence

_REQUIRED = ("timestamp", "open", "high", "low", "close")


def _valid_bar(bar: dict[str, Any]) -> bool:
    try:
        values = [float(bar[k]) for k in _REQUIRED[1:]]
        return (int(bar["timestamp"]) > 0 and all(isfinite(x) and x > 0 for x in values)
                and float(bar["high"]) >= max(float(bar["open"]), float(bar["close"]), float(bar["low"]))
                and float(bar["low"]) <= min(float(bar["open"]), float(bar["close"]), float(bar["high"])))
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def validate_bars(bars: Sequence[dict[str, Any]], *, require_contiguous_ms: int | None = None) -> list[dict[str, float]]:
    """Return normalized valid bars; reject duplicate/out-of-order times and optionally gaps."""
    out: list[dict[str, float]] = []
    previous = None
    for raw in bars:
        if not isinstance(raw, dict) or not _valid_bar(raw):
            raise ValueError("Invalid OHLC bar")
        stamp = int(raw["timestamp"])
        if previous is not None:
            if stamp <= previous:
                raise ValueError("Bars must have unique, increasing timestamps")
            if require_contiguous_ms is not None and stamp - previous != require_contiguous_ms:
                raise ValueError("Non-contiguous history; missing periods must not be filled")
        row = {"timestamp": float(stamp)}
        row.update({key: float(raw[key]) for key in ("open", "high", "low", "close")})
        if "volume" in raw and raw["volume"] not in (None, ""):
            volume = float(raw["volume"])
            if not isfinite(volume) or volume < 0:
                raise ValueError("Invalid volume")
            row["volume"] = volume
        out.append(row)
        previous = stamp
    return out


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _sign(value: float) -> int:
    return 1 if value > 0 else -1 if value < 0 else 0


def bar_features(bars: Sequence[dict[str, Any]], index: int, lookback: int = 20) -> dict[str, Any]:
    """Build causal, closed-bar features using data through the selected index only."""
    data = validate_bars(bars)
    if lookback < 3 or index < 2 * lookback or index >= len(data):
        return {"status": "INSUFFICIENT_HISTORY", "lookback": lookback}
    window = data[index - lookback + 1:index + 1]
    prior = data[index - 2 * lookback + 1:index - lookback + 1]
    closes = [x["close"] for x in data]
    returns = [(closes[i] / closes[i - 1] - 1.0) for i in range(index - lookback + 1, index + 1)]
    prior_returns = [(closes[i] / closes[i - 1] - 1.0) for i in range(index - 2 * lookback + 1, index - lookback + 1)]
    ranges = [x["high"] - x["low"] for x in window]
    atr = _mean(ranges)
    prior_atr = _mean([x["high"] - x["low"] for x in prior])
    if not atr or not prior_atr:
        return {"status": "INVALID_RANGE"}
    impulse = closes[index] - closes[index - lookback]
    previous_impulse = closes[index - lookback] - closes[index - 2 * lookback]
    path = sum(abs(closes[i] - closes[i - 1]) for i in range(index - lookback + 1, index + 1))
    efficiency = abs(impulse) / path if path > 0 else 0.0
    bar = data[index]
    upper_wick = bar["high"] - max(bar["open"], bar["close"])
    lower_wick = min(bar["open"], bar["close"]) - bar["low"]
    close_location = (bar["close"] - bar["low"]) / max(bar["high"] - bar["low"], 1e-12)
    abs_returns = [abs(x) for x in returns]
    threshold = 1.5 * (_mean(abs_returns) or 0.0)
    event_flags = [1.0 if abs(x) > threshold and threshold > 0 else 0.0 for x in returns]
    # Exponentially weighted price-jump clustering proxy; not a fitted Hawkes process.
    event_intensity = 0.0
    for flag in event_flags:
        event_intensity = 0.85 * event_intensity + flag
    short_n = max(3, lookback // 4)
    short_momentum = sum(returns[-short_n:])
    long_momentum = sum(returns)
    prior_momentum = sum(prior_returns)
    direction = _sign(long_momentum)
    weakening = max(0.0, direction * (prior_momentum - long_momentum))
    normalized_acceleration = (short_momentum - sum(returns[:short_n])) / max(atr / bar["close"], 1e-12)
    return {
        "status": "AVAILABLE",
        "timestamp": int(bar["timestamp"]),
        "lookback": lookback,
        "directional_pressure": long_momentum,
        "prior_pressure": prior_momentum,
        "short_pressure": short_momentum,
        "normalized_impulse_atr": impulse / atr,
        "path_efficiency": efficiency,
        "normalized_acceleration": normalized_acceleration,
        "range_expansion_ratio": atr / prior_atr,
        "upper_rejection_ratio": upper_wick / max(bar["high"] - bar["low"], 1e-12),
        "lower_rejection_ratio": lower_wick / max(bar["high"] - bar["low"], 1e-12),
        "close_location": close_location,
        "wave_exhaustion_proxy": weakening,
        "event_cluster_intensity_proxy": event_intensity,
        "event_count": int(sum(event_flags)),
        "volume_available": all("volume" in x for x in window),
        "volume_change": (window[-1].get("volume", 0.0) / max(window[0].get("volume", 0.0), 1e-12) - 1.0)
                          if all("volume" in x for x in window) else None,
        "evidence_class": "PRICE_DERIVED_PROXY",
        "global_fx_order_flow_available": False,
        "causal_mechanism_identified": False,
    }


def forward_outcome(bars: Sequence[dict[str, Any]], index: int, horizon: int) -> dict[str, Any]:
    """Closed-bar forward labels for event studies; callers must keep labels out of features."""
    data = validate_bars(bars)
    if horizon < 1 or index < 0 or index + horizon >= len(data):
        return {"status": "INSUFFICIENT_FORWARD_DATA"}
    entry = data[index]["close"]
    future = data[index + 1:index + horizon + 1]
    high = max(x["high"] for x in future)
    low = min(x["low"] for x in future)
    final = future[-1]["close"]
    return {
        "status": "AVAILABLE",
        "horizon": horizon,
        "forward_return": final / entry - 1.0,
        "max_favorable_excursion": high / entry - 1.0,
        "max_adverse_excursion": low / entry - 1.0,
        "future_high": high,
        "future_low": low,
    }


def family_horizon_bars(family: str, timeframe: str) -> int | None:
    """Research labels in bars; no operational horizon or signal semantics."""
    mapping = {
        ("SCALP", "M5"): 6,
        ("SCALP", "M1"): 30,
        ("SWING", "M15"): 16,
        ("SWING", "H1"): 8,
        ("MULTI_DAY", "H4"): 6,
        ("MULTI_DAY", "D1"): 5,
        ("FUTURE_TURNING_POINT", "M15"): 24,
        ("FUTURE_TURNING_POINT", "H1"): 12,
        ("FUTURE_TURNING_POINT", "H4"): 6,
    }
    return mapping.get((str(family).upper(), str(timeframe).upper()))


def research_hypotheses() -> list[dict[str, str]]:
    """Explicit, falsifiable research questions; all remain unvalidated."""
    return [
        {"id": "WAVE_EXHAUSTION_001", "hypothesis": "Causal wave-weakening features increase future reversal-event rate versus matched baseline.",
         "baseline": "prior directional pressure and simple RSI/ROC", "status": "PROPOSED_NOT_TESTED"},
        {"id": "PRICE_EVENT_CLUSTER_001", "hypothesis": "Price-jump clustering proxy adds timing information beyond ATR and absolute-return count.",
         "baseline": "rolling absolute return count and realized volatility", "status": "PROPOSED_NOT_TESTED"},
        {"id": "WAVE_PERSISTENCE_001", "hypothesis": "Path efficiency and normalized impulse improve directional continuation classification after spread.",
         "baseline": "simple sign of prior return", "status": "PROPOSED_NOT_TESTED"},
        {"id": "RANGE_REJECTION_001", "hypothesis": "Candle rejection anatomy adds information about future reversal after controlling for volatility regime.",
         "baseline": "wick ratio alone and unconditional reversal rate", "status": "PROPOSED_NOT_TESTED"},
    ]
