"""ELIA QUANT independent research engine.

Research-only forecast ensemble. It does not create broker orders or execute trades.
Probabilities are explicitly uncalibrated until the forward ledger meets its
sample and class-diversity requirements.
"""
from __future__ import annotations

from hashlib import sha256
from math import exp, isfinite, log, sqrt
from random import Random
from typing import Any

MODEL_VERSION = "elia-quant-v0.2.0"
HORIZONS = {"30m": 2, "4h": 16, "24h": 96}
MIN_BARS = 160
MAX_GAP_MS = 20 * 60 * 1000


def _wait(reason: str, **extra: Any) -> dict[str, Any]:
    return {"state": "WAIT", "model_version": MODEL_VERSION,
            "calibration": "UNCALIBRATED", "reason": reason, **extra}


def _parse_rows(snapshot: dict[str, Any], symbol: str) -> list[tuple[int, float, float, float, float]]:
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get("M15"))
    if not isinstance(raw, list):
        return []
    try:
        now_ms = int(snapshot.get("now_ms"))
    except (TypeError, ValueError, OverflowError):
        return []
    if now_ms <= 0:
        return []
    by_ts: dict[int, tuple[int, float, float, float, float]] = {}
    for row in raw:
        try:
            ts = int(row.get("ts", row.get("timestamp")))
            # This research forecast obeys the same closed-bar contract as the
            # primary adapter: a provider completion flag and elapsed M15 period
            # are both required. Missing metadata is not inferred as complete.
            if row.get("complete") is not True or ts + 15 * 60 * 1000 > now_ms:
                continue
            o, h, low, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            if ts <= 0 or not all(isfinite(x) and x > 0 for x in (o, h, low, c)):
                continue
            if h < max(o, low, c) or low > min(o, h, c):
                continue
            by_ts[ts] = (ts, o, h, low, c)
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
            continue
    return [by_ts[t] for t in sorted(by_ts)]


def _continuous_tail(rows: list[tuple[int, float, float, float, float]]) -> list[tuple[int, float, float, float, float]]:
    tail: list[tuple[int, float, float, float, float]] = []
    for row in reversed(rows):
        if tail and not (0 < tail[-1][0] - row[0] <= MAX_GAP_MS):
            break
        tail.append(row)
    return list(reversed(tail))


def _returns(rows: list[tuple[int, float, float, float, float]]) -> list[float]:
    closes = [r[4] for r in rows]
    return [log(closes[i] / closes[i-1]) for i in range(1, len(closes))]


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    data = sorted(values)
    pos = (len(data) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(data) - 1)
    return data[lo] + (data[hi] - data[lo]) * (pos - lo)


def _garch_forecast(rs: list[float]) -> dict[str, float]:
    """Constrained GARCH(1,1) variance recursion with conservative fixed parameters."""
    if len(rs) < 60:
        return {"per_bar_sigma": 0.0, "alpha": 0.08, "beta": 0.90}
    sample = rs[-500:]
    variance = sum(x*x for x in sample) / len(sample)
    alpha, beta = 0.08, 0.90
    omega = max(variance * (1.0 - alpha - beta), 1e-14)
    v = variance
    for r in sample:
        v = omega + alpha * r*r + beta * v
    return {"per_bar_sigma": sqrt(max(v, 1e-14)), "alpha": alpha, "beta": beta}


def _regime(rs: list[float]) -> dict[str, Any]:
    recent = rs[-48:]
    baseline = rs[-min(500, len(rs)):-48]
    if len(recent) < 24 or len(baseline) < 24:
        return {"state": "UNKNOWN", "volatility_ratio": None, "trend_efficiency": None}
    rv = sqrt(sum(x*x for x in recent) / len(recent))
    bv = sqrt(sum(x*x for x in baseline) / len(baseline))
    ratio = rv / max(bv, 1e-12)
    net = abs(sum(recent))
    path = sum(abs(x) for x in recent)
    efficiency = net / max(path, 1e-12)
    if ratio >= 1.8:
        state = "STRESS"
    elif efficiency >= 0.32:
        state = "TREND"
    else:
        state = "RANGE"
    return {"state": state, "volatility_ratio": round(ratio, 4),
            "trend_efficiency": round(efficiency, 4)}


def _forecast_horizon(rs: list[float], symbol: str, horizon: str, steps: int,
                      garch: dict[str, float]) -> dict[str, Any]:
    recent = rs[-min(96, len(rs)):]
    # Shrink short-horizon drift heavily; FX drift is unstable.
    drift = sum(recent) / len(recent) if recent else 0.0
    drift *= len(recent) / (len(recent) + 240.0)
    sigma = garch["per_bar_sigma"]
    sigma_h = sigma * sqrt(steps)
    drift = max(-0.20 * sigma_h, min(0.20 * sigma_h, drift * steps))
    seed_text = f"{symbol}|{horizon}|{len(rs)}|{rs[-1]:.12g}|{MODEL_VERSION}"
    rng = Random(int(sha256(seed_text.encode()).hexdigest()[:16], 16))
    sample = rs[-min(1000, len(rs)):]
    center = sum(sample) / len(sample)
    centered = [x - center for x in sample]
    paths: list[float] = []
    for _ in range(1200):
        pos = rng.randrange(len(centered))
        total = drift
        remaining = steps
        while remaining:
            block = min(4, remaining)
            for _ in range(block):
                total += centered[pos]
                pos = (pos + 1) % len(centered)
            remaining -= block
        paths.append(total)
    # A flat band prevents tiny price moves from being presented as direction.
    flat_band = max(0.20 * sigma_h, 1e-8)
    down = sum(x < -flat_band for x in paths) / len(paths)
    flat = sum(-flat_band <= x <= flat_band for x in paths) / len(paths)
    up = sum(x > flat_band for x in paths) / len(paths)
    return {
        "horizon": horizon,
        "steps_m15": steps,
        "probabilities": {"DOWN": round(down, 4), "FLAT": round(flat, 4), "UP": round(up, 4)},
        "return_quantiles": {
            "p10": round(_quantile(paths, .10), 6),
            "p50": round(_quantile(paths, .50), 6),
            "p90": round(_quantile(paths, .90), 6),
        },
        "flat_band": round(flat_band, 8),
        "status": "RESEARCH_ONLY",
    }


def forecast_symbol(snapshot: dict[str, Any], symbol: str) -> dict[str, Any]:
    rows = _continuous_tail(_parse_rows(snapshot, symbol))
    if len(rows) < MIN_BARS:
        return _wait(f"حداقل {MIN_BARS} کندل پیوسته M15 لازم است؛ موجود: {len(rows)}",
                     symbol=symbol, usable_bars=len(rows))
    rs = _returns(rows)
    if len(rs) < MIN_BARS - 1:
        return _wait("تاریخچه بازده کافی نیست", symbol=symbol)
    latest_ts = rows[-1][0]
    now_ms = snapshot.get("now_ms")
    if now_ms is not None:
        try:
            age = int(now_ms) - latest_ts
            if age < -60_000 or age > 45 * 60 * 1000:
                return _wait("آخرین کندل M15 تازه یا معتبر نیست", symbol=symbol,
                             latest_bar_ts=latest_ts, age_ms=age)
        except (TypeError, ValueError):
            return _wait("زمان مرجع بازار نامعتبر است", symbol=symbol)
    garch = _garch_forecast(rs)
    regime = _regime(rs)
    forecasts = {
        name: _forecast_horizon(rs, symbol, name, steps, garch)
        for name, steps in HORIZONS.items()
    }
    return {
        "state": "FORECAST",
        "symbol": symbol,
        "model_version": MODEL_VERSION,
        "calibration": "UNCALIBRATED",
        "usable_bars": len(rows),
        "latest_bar_ts": latest_ts,
        "regime": regime,
        "volatility_model": {"type": "GARCH(1,1)-fixed-parameters",
                             "per_m15_bar_sigma": round(garch["per_bar_sigma"], 8),
                             "alpha": garch["alpha"], "beta": garch["beta"]},
        "horizons": forecasts,
        "warning": "این احتمال‌ها آزمایشی و کالیبره‌نشده‌اند؛ سیگنال معاملاتی یا احتمال برد نیستند.",
    }


def forecast_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    symbols = {}
    for symbol in ("EURUSD", "GBPUSD", "USDJPY"):
        try:
            symbols[symbol] = forecast_symbol(snapshot, symbol)
        except Exception as exc:
            symbols[symbol] = _wait(f"محاسبه پیش‌بینی متوقف شد: {type(exc).__name__}", symbol=symbol)
    states = [v.get("state") for v in symbols.values()]
    return {"state": "FORECAST" if "FORECAST" in states else "WAIT",
            "model_version": MODEL_VERSION, "symbols": symbols,
            "execution_enabled": False}
