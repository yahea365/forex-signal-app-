"""Research-only native-timeframe probabilistic FX forecast. No trade execution."""
from __future__ import annotations
from math import exp, log, sqrt
from datetime import datetime, timezone
import hashlib, random, time

try:
    from regime_hmm_v1 import infer_regime
except ImportError:
    from .regime_hmm_v1 import infer_regime

# Horizon lengths are expressed in bars of the native timeframe, not all M15.
HORIZONS = {
    "6h": ("M15", 24),
    "24h": ("M15", 96),
    "3d": ("H1", 72),
    "7d": ("H4", 42),
    "14d": ("H4", 84),
    "30d": ("H4", 180),
}
TIMEFRAME_MS = {"M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}
MIN_BARS_BY_TIMEFRAME = {"M15": 160, "H1": 160, "H4": 160, "D1": 60}
MAX_AGE_MS = {"M15": 3_600_000, "H1": 7_200_000, "H4": 14_400_000, "D1": 5 * 86_400_000}
MIN_BARS = 160
MODEL_VERSION = "probabilistic-forecast-v1.1-mtf"


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _returns(closes):
    return [log(closes[i] / closes[i - 1]) for i in range(1, len(closes))
            if closes[i] > 0 and closes[i - 1] > 0]


def _quantile(values, q):
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _ewma_vol(returns, lam=.94):
    if not returns:
        return 0.0
    initial = min(20, len(returns))
    variance = sum(value * value for value in returns[:initial]) / initial
    for value in returns:
        variance = lam * variance + (1 - lam) * value * value
    return sqrt(max(variance, 1e-14))


def _regime_filter(returns):
    if len(returns) < 60:
        return {"state": "UNKNOWN", "probabilities": {"RANGE": None, "TREND": None, "STRESS": None}}
    recent = returns[-48:]
    volatility = _ewma_vol(recent)
    mean = sum(recent) / len(recent)
    direction = abs(mean) / max(volatility, 1e-12)
    baseline = returns[-min(500, len(returns)):-48] or returns[:-1]
    cutoff = _quantile([abs(value) for value in baseline], .90)
    stress = sum(abs(value) > cutoff for value in recent) / len(recent) if cutoff > 0 else 0
    base_volatility = _ewma_vol(returns[:-48])
    stress_probability = _clamp(
        stress * 1.6 + (.25 if base_volatility and volatility > 1.8 * base_volatility else 0),
        .02, .85,
    )
    trend_probability = _clamp((direction - .08) * 1.8, .03, .85) * (1 - stress_probability)
    range_probability = max(.01, 1 - stress_probability - trend_probability)
    total = stress_probability + trend_probability + range_probability
    probabilities = {
        "RANGE": range_probability / total,
        "TREND": trend_probability / total,
        "STRESS": stress_probability / total,
    }
    return {"state": max(probabilities, key=probabilities.get),
            "probabilities": {key: round(value, 4) for key, value in probabilities.items()}}


def _drift(returns):
    if len(returns) < 40:
        return 0.0, {}
    windows = {
        "short": returns[-24:],
        "medium": returns[-96:],
        "long": returns[-min(480, len(returns)):],
    }
    estimates = {
        key: (sum(sample) / len(sample)) * (len(sample) / (len(sample) + 160.0))
        for key, sample in windows.items()
    }
    weights = {"short": .45, "medium": .35, "long": .20}
    return sum(estimates[key] * weights[key] for key in weights), estimates


def _bounded_horizon_drift(drift, volatility, steps):
    """Cap uncalibrated cumulative drift to 0.25 sigma at the selected horizon."""
    drift_cap = 0.25 * volatility / sqrt(max(steps, 1))
    return _clamp(drift, -drift_cap, drift_cap)


def _bootstrap(returns, drift, volatility, steps, seed, n=1000):
    rng = random.Random(seed)
    sample = returns[-min(1000, len(returns)):]
    if len(sample) < 30:
        return []
    average = sum(sample) / len(sample)
    centered = [value - average for value in sample]
    scale = _clamp(volatility / max(_ewma_vol(sample), 1e-12), .45, 2.8)
    bounded_drift = _bounded_horizon_drift(drift, volatility, steps)
    outcomes = []
    for _ in range(n):
        position = rng.randrange(len(centered))
        total = 0.0
        remaining = steps
        while remaining:
            run = min(4, remaining)
            for _index in range(run):
                total += bounded_drift + centered[position] * scale
                position = (position + 1) % len(centered)
            remaining -= run
            if rng.random() < .35:
                position = rng.randrange(len(centered))
        outcomes.append(total)
    return outcomes


def _parse_closes(snapshot, symbol, timeframe):
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get(timeframe))
    if not isinstance(raw, list):
        return [], []
    interval_ms = TIMEFRAME_MS[timeframe]
    parsed = {}
    for row in raw:
        if not isinstance(row, dict):
            continue
        try:
            timestamp = int(row.get("ts", row.get("timestamp")))
            opening, high, low, close = (float(row[key]) for key in ("open", "high", "low", "close"))
            if (timestamp <= 0 or min(opening, high, low, close) <= 0
                    or high < max(opening, low, close) or low > min(opening, high, close)):
                continue
            parsed[timestamp] = close
        except (TypeError, ValueError, OverflowError, KeyError):
            continue
    ordered = sorted(parsed.items())
    tail = []
    for item in reversed(ordered):
        if tail:
            newer_ts, older_ts = tail[-1][0], item[0]
            gap = newer_ts - older_ts
            older_dt = datetime.fromtimestamp(older_ts / 1000, tz=timezone.utc)
            newer_dt = datetime.fromtimestamp(newer_ts / 1000, tz=timezone.utc)
            near_interval = abs(gap - interval_ms) <= 2000
            if timeframe == "D1":
                session_gap = (
                    older_dt.weekday() == 4 and newer_dt.weekday() in (0, 1)
                    and 36 * 3_600_000 <= gap <= 5 * 86_400_000
                )
            else:
                session_gap = (
                    older_dt.weekday() == 4 and newer_dt.weekday() in (6, 0)
                    and 36 * 3_600_000 <= gap <= 72 * 3_600_000
                )
            if not (near_interval or session_gap):
                break
        tail.append(item)
    tail.reverse()
    return [item[1] for item in tail], [item[0] for item in tail]


def forecast_symbol(snapshot, symbol):
    now_ms = int(time.time() * 1000)
    data = {timeframe: _parse_closes(snapshot, symbol, timeframe)
            for timeframe in ("M15", "H1", "H4")}
    bars_used = {timeframe: len(data[timeframe][0]) for timeframe in data}
    dxy = snapshot.get("dxy") if isinstance(snapshot.get("dxy"), dict) else {}
    news = snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {}
    dxy_state = str(dxy.get("trend", "UNKNOWN")).upper()
    dxy_status = str(dxy.get("status", "UNKNOWN")).lower()
    usd_strength = dxy_state in {"BUY", "BULLISH", "UP", "STRONG", "STRONGER", "RISING"}
    usd_weakness = dxy_state in {"SELL", "BEARISH", "DOWN", "WEAK", "WEAKER", "FALLING"}
    dxy_valid = dxy_status in {"ok", "valid", "fresh", "received"}
    pair_dxy_effect = ("BEARISH" if usd_strength else "BULLISH" if usd_weakness else "NEUTRAL")
    news_state = str(news.get("status", "UNKNOWN")).upper()
    news_penalty = .10 if news_state in ("HIGH_RISK", "BLOCKED") else 0.0

    forecasts = {}
    drift_components = {}
    volatility_by_timeframe = {}
    regimes = {}
    for label, (timeframe, steps) in HORIZONS.items():
        closes, stamps = data[timeframe]
        required = max(MIN_BARS_BY_TIMEFRAME[timeframe], steps if label == "30d" else 0)
        if len(closes) < required:
            forecasts[label] = {
                "state": "WAIT", "timeframe": timeframe, "bars_used": len(closes),
                "bars_required": required,
                "reason": f"تاریخچه پیوسته {timeframe} کافی نیست: {len(closes)} از {required} کندل لازم است.",
            }
            continue
        as_of_ms = stamps[-1] + TIMEFRAME_MS[timeframe]
        age_ms = now_ms - as_of_ms
        if age_ms < -300_000 or age_ms > MAX_AGE_MS[timeframe]:
            forecasts[label] = {
                "state": "WAIT", "timeframe": timeframe, "bars_used": len(closes),
                "bars_required": required,
                "reason": f"آخرین کندل بسته {timeframe} خارج از محدوده تازگی مجاز است.",
            }
            continue

        returns = _returns(closes)
        heuristic_regime = _regime_filter(returns)
        hmm_regime = infer_regime(returns)
        regime = hmm_regime if hmm_regime.get("state") != "UNKNOWN" else heuristic_regime
        drift, scales = _drift(returns)
        volatility = _ewma_vol(returns)
        dxy_adjustment = 0.0
        if dxy_valid and (usd_strength or usd_weakness):
            # Stronger USD normally pressures EURUSD and GBPUSD; weaker USD supports them.
            dxy_adjustment = (-1 if usd_strength else 1) * volatility * .08
            drift += dxy_adjustment

        seed = int(hashlib.sha256(
            f"{symbol}:{stamps[-1]}:{label}:{MODEL_VERSION}".encode()
        ).hexdigest()[:8], 16)
        paths = _bootstrap(returns, drift, volatility, steps, seed)
        if not paths:
            forecasts[label] = {
                "state": "WAIT", "timeframe": timeframe, "bars_used": len(closes),
                "bars_required": required, "reason": "نمونه بازده کافی برای شبیه‌سازی وجود ندارد.",
            }
            continue
        flat_band = max(volatility * sqrt(steps) * .10, 1e-8)
        up = sum(value > flat_band for value in paths) / len(paths)
        down = sum(value < -flat_band for value in paths) / len(paths)
        flat = max(0.0, 1 - up - down)
        q10, q50, q90 = (_quantile(paths, quantile) for quantile in (.10, .50, .90))
        quality = _clamp(
            (len(returns) / 800) * (.85 if regime["state"] != "UNKNOWN" else .45)
            * (1 - news_penalty), .15, .85,
        )
        direction = "NEUTRAL" if abs(up - down) < .08 else ("BULLISH" if up > down else "BEARISH")
        last = closes[-1]
        forecasts[label] = {
            "state": "FORECAST_AVAILABLE", "timeframe": timeframe,
            "direction": direction,
            "model_probability_up_pct": round(up * 100, 1),
            "model_probability_down_pct": round(down * 100, 1),
            "model_probability_flat_pct": round(flat * 100, 1),
            "median_price": round(last * exp(q50), 6),
            "price_interval_80": [round(last * exp(q10), 6), round(last * exp(q90), 6)],
            "expected_change_pct": round((exp(sum(paths) / len(paths)) - 1) * 100, 3),
            "uncertainty_pct_1sigma": round(volatility * sqrt(steps) * 100, 3),
            "range_estimate_pct_1sigma": round(volatility * sqrt(steps) * 100, 3),
            "model_quality_score": round(quality * 100, 1),
            "regime": regime["state"], "regime_method": regime.get("model", "heuristic_threshold_fallback"),
            "directional_drift_cap_sigma": 0.25,
            "dxy_adjustment_per_bar": round(dxy_adjustment, 9),
            "bars_used": len(closes), "bars_required": required,
            "as_of_ms": as_of_ms, "last_close": last,
            "flat_threshold": last * flat_band,
            "calibration": "NOT_CALIBRATED",
            "status": "RESEARCH_ONLY_UNCALIBRATED",
        }
        drift_components[timeframe] = {key: round(value, 9) for key, value in scales.items()}
        volatility_by_timeframe[timeframe] = round(volatility, 9)
        regimes[timeframe] = regime

    ready = any(item.get("state") == "FORECAST_AVAILABLE" for item in forecasts.values())
    latest_candidates = [item["as_of_ms"] for item in forecasts.values() if item.get("as_of_ms")]
    return {
        "symbol": symbol, "state": "FORECAST_AVAILABLE" if ready else "WAIT",
        "reason": None if ready else "برای هیچ افق زمانی داده پیوسته و تازه کافی وجود ندارد.",
        "as_of_ms": max(latest_candidates) if latest_candidates else None,
        "last_close": data["M15"][0][-1] if data["M15"][0] else None,
        "bars_used": bars_used["M15"], "bars_used_by_timeframe": bars_used,
        "regimes_by_timeframe": regimes,
        "drift_components_per_timeframe": drift_components,
        "ewma_volatility_by_timeframe": volatility_by_timeframe,
        "dxy_context": {"trend": dxy_state, "status": dxy_status, "effect_on_eur_gbp": pair_dxy_effect},
        "news_context": {"status": news_state, "uncertainty_penalty": news_penalty},
        "horizons": forecasts, "calibration": "NOT_CALIBRATED",
        "warning": "احتمال‌ها مدل‌محور و کالیبره‌نشده‌اند؛ احتمال برد معامله نیستند.",
    }


def forecast_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        return {"engine": MODEL_VERSION, "state": "WAIT", "reason": "داده بازار در دسترس نیست.",
                "symbols": {}, "execution_enabled": False}
    symbols = {symbol: forecast_symbol(snapshot, symbol) for symbol in ("EURUSD", "GBPUSD")}
    ready = any(item["state"] == "FORECAST_AVAILABLE" for item in symbols.values())
    return {
        "engine": MODEL_VERSION, "state": "AVAILABLE" if ready else "WAIT",
        "generated_for": ["EURUSD", "GBPUSD"], "horizons": list(HORIZONS),
        "symbols": symbols,
        "methodology": [
            "native-timeframe horizon mapping (M15/H1/H4)",
            "multi-scale shrinkage drift", "EWMA volatility",
            "three-state diagonal Gaussian HMM regime posterior",
            "block-bootstrap Monte Carlo", "bounded DXY/news context",
        ],
        "execution_enabled": False, "calibration": "NOT_CALIBRATED",
        "note": "پیش‌بینی‌ها پژوهشی‌اند؛ پیش از هر توصیه‌ای به ثبت زنده، walk-forward و کالیبراسیون نیاز دارند.",
    }
