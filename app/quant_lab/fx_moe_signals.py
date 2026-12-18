"""FX-only Mixture-of-Experts overlay for the independent ELIA QUANT app.

Supports EURUSD, GBPUSD and USDJPY with pair-specific quote precision and pip costs.
Adds advisory swing/multi-day candidates without changing baseline signals or
executing orders; expert weights are transparent priors, not fitted probabilities.

The expert weights are transparent priors (not online-trained weights).
Causal statistics are diagnostics, not proof of structural causation.
"""
from __future__ import annotations

from collections import Counter
from math import isfinite, log, sqrt
import os
from statistics import mean
from typing import Any, Sequence

SUPPORTED = {"EURUSD", "GBPUSD", "USDJPY"}
MODEL_VERSION = "elia-quant-fx-moe-v1.2"


def _num(value: Any, default: float = 0.0) -> float:
    try:
        x = float(value)
        return x if isfinite(x) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _clamp(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _closes(bars: Sequence[Any]) -> list[float]:
    return [_num(getattr(b, "close", 0.0)) for b in bars]


def _ema(values: Sequence[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1.0)
    value = sum(values[:period]) / period
    for item in values[period:]:
        value = alpha * item + (1.0 - alpha) * value
    return value


def _atr(bars: Sequence[Any], period: int = 14) -> float:
    if len(bars) < 2:
        return 0.0
    rows = bars[-(period + 1):]
    tr = []
    for previous, current in zip(rows, rows[1:]):
        tr.append(max(
            _num(getattr(current, "high", 0)) - _num(getattr(current, "low", 0)),
            abs(_num(getattr(current, "high", 0)) - _num(getattr(previous, "close", 0))),
            abs(_num(getattr(current, "low", 0)) - _num(getattr(previous, "close", 0))),
        ))
    return mean(tr) if tr else 0.0


def _rsi(values: Sequence[float], period: int = 14) -> float | None:
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(0.0, x) for x in changes]
    losses = [max(0.0, -x) for x in changes]
    ag, al = mean(gains[:period]), mean(losses[:period])
    for gain, loss in zip(gains[period:], losses[period:]):
        ag = (ag * (period - 1) + gain) / period
        al = (al * (period - 1) + loss) / period
    if al <= 1e-14:
        return 100.0 if ag > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + ag / al)


def _trend_expert(bars: Sequence[Any]) -> dict[str, Any]:
    values = _closes(bars)
    if len(values) < 30 or any(x <= 0 for x in values):
        return {"available": False, "score": None, "reason": "history_unavailable"}
    e20, e50 = _ema(values[-120:], 20), _ema(values[-200:], 50)
    atr = _atr(bars)
    if e20 is None or e50 is None or atr <= 0:
        return {"available": False, "score": None, "reason": "indicators_unavailable"}
    slope = (values[-1] - values[-6]) / atr if len(values) >= 6 else 0.0
    separation = (e20 - e50) / atr
    score = _clamp(0.55 * _clamp(separation / 1.5) + 0.45 * _clamp(slope / 2.0))
    return {"available": True, "score": round(score, 4),
            "ema20": round(e20, 6), "ema50": round(e50, 6),
            "slope_atr": round(slope, 4)}


def _mean_reversion_expert(bars: Sequence[Any]) -> dict[str, Any]:
    values = _closes(bars)
    atr = _atr(bars)
    rsi = _rsi(values)
    ema20 = _ema(values[-120:], 20) if values else None
    if len(values) < 30 or atr <= 0 or rsi is None or ema20 is None:
        return {"available": False, "score": None, "reason": "history_unavailable"}
    z = (values[-1] - ema20) / atr
    # Reversion pressure rises gradually; it is not an RSI hard gate.
    score = _clamp((-((rsi - 50.0) / 25.0) * 0.55) - (_clamp(z / 2.0) * 0.45))
    return {"available": True, "score": round(score, 4),
            "rsi": round(rsi, 2), "ema20_distance_atr": round(z, 4)}


def _volume_expert(bars: Sequence[Any]) -> dict[str, Any]:
    rows = []
    for bar in bars[-40:]:
        volume = getattr(bar, "volume", None)
        if volume is None or _num(volume, -1) <= 0:
            continue
        rows.append((bar, _num(volume)))
    if len(rows) < 12:
        return {"available": False, "score": None,
                "reason": "real_volume_or_tick_volume_not_supplied"}
    volumes = [v for _, v in rows]
    baseline = mean(volumes[-21:-1]) if len(volumes) > 2 else mean(volumes)
    if baseline <= 0:
        return {"available": False, "score": None, "reason": "invalid_volume_baseline"}
    rvol = volumes[-1] / baseline
    bar = rows[-1][0]
    span = max(_num(bar.high) - _num(bar.low), 1e-12)
    close_location = 2.0 * ((_num(bar.close) - _num(bar.low)) / span) - 1.0
    price_direction = 1.0 if _num(bar.close) > _num(bar.open) else -1.0 if _num(bar.close) < _num(bar.open) else 0.0
    score = _clamp((0.55 * close_location + 0.45 * price_direction) * _clamp(rvol / 1.8))
    return {"available": True, "score": round(score, 4), "relative_volume": round(rvol, 3),
            "basis": "provider_volume_only_no_synthetic_vpin"}


def _macro_expert(market: Any, news_context: dict[str, Any] | None) -> dict[str, Any]:
    parts = []
    dxy_bias = getattr(market, "dxy_bias", None)
    if dxy_bias is not None and isfinite(_num(dxy_bias, float("nan"))):
        parts.append((0.65, _clamp(_num(dxy_bias))))
    event_scores = []
    now_events = (news_context or {}).get("events") or []
    for event in now_events:
        if not isinstance(event, dict):
            continue
        bias = str(event.get("pair_bias", "")).lower()
        direction = 1.0 if bias == "positive" else -1.0 if bias == "negative" else 0.0
        if not direction:
            continue
        impact = {"high": 1.0, "medium": 0.65, "low": 0.35}.get(str(event.get("impact")), 0.25)
        age_min = max(0.0, (_num((news_context or {}).get("now_ms")) -
                            _num(event.get("event_at_ms"))) / 60_000.0)
        recency = 0.5 ** (age_min / 240.0)
        reaction = event.get("reaction") or {}
        measured = reaction.get("direction") if reaction.get("status") == "measured" else None
        reaction_sign = 1.0 if measured == "UP" else -1.0 if measured == "DOWN" else 0.0
        # The published event surprise is primary; measured M5 reaction is a
        # modest corroboration/contradiction term, never a veto.
        value = direction * impact * recency
        if reaction_sign:
            value = 0.8 * value + 0.2 * reaction_sign * impact * recency
        event_scores.append(value)
    if event_scores:
        parts.append((0.35, _clamp(mean(event_scores))))
    if not parts:
        return {"available": False, "score": None, "reason": "no_validated_macro_context"}
    total_weight = sum(w for w, _ in parts)
    score = sum(w * v for w, v in parts) / total_weight
    return {"available": True, "score": round(_clamp(score), 4),
            "dxy_pair_bias": None if dxy_bias is None else round(_num(dxy_bias), 4),
            "news_event_count": len(event_scores)}


def _intermarket_expert(pair_bars: Sequence[Any], dxy_bars: Any) -> dict[str, Any]:
    if not isinstance(dxy_bars, list) or len(pair_bars) < 30:
        return {"available": False, "score": None, "reason": "aligned_dxy_history_unavailable"}
    dxy_by_ts = {}
    for row in dxy_bars:
        if not isinstance(row, dict):
            continue
        ts = int(_num(row.get("ts")))
        close = _num(row.get("close"))
        if ts > 0 and close > 0:
            dxy_by_ts[ts] = close
    aligned = []
    for bar in pair_bars:
        ts = int(_num(getattr(bar, "time", 0)))
        pair_close = _num(getattr(bar, "close", 0))
        if ts in dxy_by_ts and pair_close > 0:
            aligned.append((ts, pair_close, dxy_by_ts[ts]))
    aligned.sort()
    if len(aligned) < 25:
        return {"available": False, "score": None, "reason": "fewer_than_25_aligned_h1_bars"}
    pair_returns = [log(aligned[i][1] / aligned[i-1][1]) for i in range(1, len(aligned))]
    dxy_returns = [log(aligned[i][2] / aligned[i-1][2]) for i in range(1, len(aligned))]
    n = min(len(pair_returns), len(dxy_returns), 80)
    x, y = dxy_returns[-n:], pair_returns[-n:]
    mx, my = mean(x), mean(y)
    vx = sum((v-mx)**2 for v in x)
    vy = sum((v-my)**2 for v in y)
    corr = sum((x[i]-mx)*(y[i]-my) for i in range(n)) / sqrt(max(vx*vy, 1e-24))
    last_dxy_return = x[-1]
    score = _clamp(-1.0 * (1.0 if corr < 0 else -1.0) * _clamp(abs(corr)) *
                   (1.0 if last_dxy_return > 0 else -1.0 if last_dxy_return < 0 else 0.0))
    return {"available": True, "score": round(score, 4),
            "correlation_pair_dxy": round(corr, 4),
            "last_dxy_return": round(last_dxy_return, 6)}


def _regime(h4_trend: dict[str, Any], h1_trend: dict[str, Any]) -> str:
    values = [abs(_num(x.get("score"))) for x in (h4_trend, h1_trend) if x.get("available")]
    if len(values) == 2 and mean(values) >= 0.38:
        return "TREND"
    return "RANGE_OR_TRANSITION"


def _weights(regime: str) -> dict[str, float]:
    # Transparent Meta-Learner priors: regime-aware, not fitted to future labels.
    if regime == "TREND":
        return {"trend": .34, "mean_reversion": .13, "volume": .09, "macro": .24, "intermarket": .20}
    return {"trend": .19, "mean_reversion": .29, "volume": .10, "macro": .22, "intermarket": .20}


def _weighted(experts: dict[str, dict[str, Any]], weights: dict[str, float]) -> dict[str, Any]:
    active = [(name, weights[name], _num(item.get("score")))
              for name, item in experts.items()
              if item.get("available") and item.get("score") is not None and weights.get(name, 0) > 0]
    if not active:
        return {"score": 0.0, "active": [], "coverage": 0.0,
                "aleatoric_uncertainty": 1.0, "epistemic_uncertainty": 1.0}
    total = sum(w for _, w, _ in active)
    score = sum(w * s for _, w, s in active) / total
    variance = sum(w * (s - score) ** 2 for _, w, s in active) / total
    coverage = sum(weights[name] for name, _, _ in active)
    return {
        "score": round(_clamp(score), 4),
        "active": [name for name, _, _ in active],
        "coverage": round(coverage, 4),
        "aleatoric_uncertainty": round(sqrt(max(0.0, variance)), 4),
        "epistemic_uncertainty": round(1.0 - coverage, 4),
    }


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    values = sorted(values)
    pos = (len(values)-1) * q
    low = int(pos)
    high = min(low+1, len(values)-1)
    return values[low] + (values[high]-values[low]) * (pos-low)


def _historical_excursions(bars: Sequence[Any], direction: str, holding: int) -> dict[str, Any]:
    """Estimate MAE/MFE from fully completed historical windows, never the current future."""
    side = 1.0 if direction == "BUY" else -1.0
    maes, mfes = [], []
    end = len(bars) - max(1, holding)
    for i in range(20, end):
        entry = _num(getattr(bars[i+1], "open", 0))
        window = bars[i+1:i+1+holding]
        if entry <= 0 or not window:
            continue
        highs = [_num(getattr(b, "high", 0)) for b in window]
        lows = [_num(getattr(b, "low", 0)) for b in window]
        adverse = max(0.0, entry - min(lows)) if side > 0 else max(0.0, max(highs) - entry)
        favorable = max(0.0, max(highs) - entry) if side > 0 else max(0.0, entry - min(lows))
        maes.append(adverse)
        mfes.append(favorable)
    if len(maes) < 8:
        return {"samples": len(maes), "p75_mae": None, "p65_mfe": None,
                "status": "INSUFFICIENT_HISTORICAL_WINDOWS"}
    return {"samples": len(maes), "p75_mae": round(_quantile(maes, .75), 8),
            "p65_mfe": round(_quantile(mfes, .65), 8), "status": "HISTORICAL_ESTIMATE"}


def _risk_plan(bars: Sequence[Any], direction: str, holding: int,
               price_decimals: int = 5) -> dict[str, Any] | None:
    if len(bars) < 30:
        return None
    entry = _num(getattr(bars[-1], "close", 0))
    atr = _atr(bars)
    if entry <= 0 or atr <= 0:
        return None
    recent = bars[-20:]
    if direction == "BUY":
        pivot = min(_num(getattr(b, "low", entry)) for b in recent) - .12 * atr
        structural_distance = max(0.0, entry - pivot)
    else:
        pivot = max(_num(getattr(b, "high", entry)) for b in recent) + .12 * atr
        structural_distance = max(0.0, pivot - entry)
    excursions = _historical_excursions(bars, direction, holding)
    mae = excursions.get("p75_mae") or 0.0
    mfe = excursions.get("p65_mfe") or 0.0
    stop_distance = max(1.5 * atr, structural_distance, mae)
    # ATR is only a fallback/complement. MFE and structural levels have a say.
    target_distance = max(1.25 * stop_distance, 1.4 * atr, mfe)
    sign = 1.0 if direction == "BUY" else -1.0
    return {
        "entry": round(entry, price_decimals),
        "stop_loss": round(entry - sign * stop_distance, price_decimals),
        "take_profits": [round(entry + sign * target_distance * k, price_decimals) for k in (1.0, 1.7, 2.4)],
        "atr": round(atr, 6),
        "stop_distance": round(stop_distance, 6),
        "target_distance": round(target_distance, 6),
        "mae_mfe": excursions,
        "stop_basis": "MAX_STRUCTURAL_ATR_MAE75",
        "target_basis": "MAX_MFE65_ATR_AND_R_MULTIPLE",
    }


def _linear_r2(target: list[float], features: list[list[float]]) -> float:
    if len(target) < 10:
        return 0.0
    # Small ridge-regularized normal equations with a bias column.
    cols = len(features[0]) + 1
    x = [[1.0] + [row[j] for j in range(cols-1)] for row in features]
    a = [[sum(row[i]*row[j] for row in x) + (1e-8 if i == j else 0.0)
          for j in range(cols)] for i in range(cols)]
    b = [sum(row[i] * target[k] for k, row in enumerate(x)) for i in range(cols)]
    for i in range(cols):
        pivot = max(range(i, cols), key=lambda r: abs(a[r][i]))
        if abs(a[pivot][i]) < 1e-14:
            return 0.0
        a[i], a[pivot] = a[pivot], a[i]
        b[i], b[pivot] = b[pivot], b[i]
        scale = a[i][i]
        a[i] = [v/scale for v in a[i]]
        b[i] /= scale
        for row in range(cols):
            if row == i:
                continue
            factor = a[row][i]
            if factor:
                a[row] = [a[row][j] - factor*a[i][j] for j in range(cols)]
                b[row] -= factor*b[i]
    fitted = [sum(b[j]*x[i][j] for j in range(cols)) for i in range(len(x))]
    center = mean(target)
    total = sum((v-center)**2 for v in target)
    residual = sum((target[i]-fitted[i])**2 for i in range(len(target)))
    return max(-1.0, min(1.0, 1.0 - residual/max(total, 1e-18)))


def _transfer_entropy(source: list[float], target: list[float], bins: int = 3) -> float:
    n = min(len(source), len(target))
    if n < 20:
        return 0.0
    # T(X[t-1] -> Y[t] | Y[t-1]); equal-width bins on robust rank thresholds.
    def bucket(values: list[float], value: float) -> int:
        ordered = sorted(values)
        q1, q2 = ordered[len(ordered)//3], ordered[(2*len(ordered))//3]
        return 0 if value <= q1 else 1 if value <= q2 else 2
    triples = [(bucket(source[:-1], source[i-1]), bucket(target[:-1], target[i-1]),
                bucket(target[:-1], target[i])) for i in range(1, n)]
    c_xyz, c_yx, c_y, c_xy = Counter(), Counter(), Counter(), Counter()
    for x, yp, y in triples:
        c_xyz[(x, yp, y)] += 1
        c_yx[(x, yp)] += 1
        c_y[(yp, y)] += 1
        c_xy[yp] += 1
    total = len(triples)
    te = 0.0
    for (x, yp, y), count in c_xyz.items():
        pxyz = count / total
        p_y_given_xyp = count / max(c_yx[(x, yp)], 1)
        p_y_given_yp = c_y[(yp, y)] / max(c_xy[yp], 1)
        if p_y_given_xyp > 0 and p_y_given_yp > 0:
            te += pxyz * log(p_y_given_xyp / p_y_given_yp)
    return max(0.0, te)


def causal_diagnostics(pair_bars: Sequence[Any], dxy_bars: Any) -> dict[str, Any]:
    """Lightweight lag diagnostics; results are explicitly not causal proof."""
    if not isinstance(dxy_bars, list):
        return {"state": "UNAVAILABLE", "reason": "DXY history unavailable"}
    dxy = {int(_num(x.get("ts"))): _num(x.get("close"))
           for x in dxy_bars if isinstance(x, dict) and _num(x.get("ts")) > 0 and _num(x.get("close")) > 0}
    aligned = []
    for bar in pair_bars:
        ts = int(_num(getattr(bar, "time", 0)))
        close = _num(getattr(bar, "close", 0))
        if ts in dxy and close > 0:
            aligned.append((ts, close, dxy[ts]))
    aligned.sort()
    if len(aligned) < 30:
        return {"state": "INSUFFICIENT", "aligned_bars": len(aligned),
                "note": "علّیت قابل تأیید نیست؛ تاریخچه هم‌زمان کافی نیست."}
    y_all = [log(aligned[i][1] / aligned[i-1][1]) for i in range(1, len(aligned))]
    x_all = [log(aligned[i][2] / aligned[i-1][2]) for i in range(1, len(aligned))]
    y = y_all[1:]
    own_lag = [[y_all[i-1]] for i in range(1, len(y_all))]
    with_x = [[y_all[i-1], x_all[i-1]] for i in range(1, len(y_all))]
    baseline_r2 = _linear_r2(y, own_lag)
    augmented_r2 = _linear_r2(y, with_x)
    placebo_x = x_all[1:] + x_all[:1]
    placebo_r2 = _linear_r2(y, [[y_all[i-1], placebo_x[i-1]] for i in range(1, len(y_all))])
    te = _transfer_entropy(x_all, y_all)
    return {
        "state": "DIAGNOSTIC_ONLY",
        "aligned_bars": len(aligned),
        "granger_style_r2_lift": round(augmented_r2 - baseline_r2, 6),
        "transfer_entropy_nats": round(te, 6),
        "placebo_r2_lift": round(placebo_r2 - baseline_r2, 6),
        "interpretation": "آزمون‌های پیش‌بینانه/اطلاعاتی‌اند؛ اثبات علت واقعی نیستند و برای تصمیم ورود استفاده نمی‌شوند.",
    }


def _swing_reversal_confirmation(market: Any, direction: str) -> dict[str, Any]:
    """Require H1/H4 alignment plus a completed H1 structure break before reversal."""
    h1, h4, d1 = market.h1, market.h4, market.d1
    t1, t4, td = _trend_expert(h1), _trend_expert(h4), _trend_expert(d1)
    sign = 1.0 if direction == "BUY" else -1.0
    s1, s4, sd = _num(t1.get("score")), _num(t4.get("score")), _num(td.get("score"))
    aligned = bool(t1.get("available") and t4.get("available") and
                   s1 * sign >= 0.25 and s4 * sign >= 0.25)
    structure_break = False
    if len(h1) >= 14:
        last_close = _num(getattr(h1[-1], "close", 0))
        prior = h1[-13:-1]
        if direction == "BUY":
            structure_break = last_close > max(_num(getattr(b, "high", 0)) for b in prior)
        else:
            structure_break = last_close < min(_num(getattr(b, "low", 0)) for b in prior)
    d1_conflict = bool(td.get("available") and sd * sign <= -0.55)
    # D1 is slower-horizon context, not a hard veto when H1/H4 and H1 structure confirm.
    confirmed = aligned and structure_break
    return {
        "watch": bool(aligned or structure_break),
        "confirmed": confirmed,
        "checks": {
            "h1_trend_score": round(s1, 4), "h4_trend_score": round(s4, 4),
            "d1_trend_score": round(sd, 4) if td.get("available") else None,
            "h1_h4_aligned": aligned, "h1_structure_break": structure_break,
            "d1_strongly_opposed": d1_conflict,
        },
        "required": ["H1/H4 trend alignment >= 0.25", "completed H1 12-bar structure break"],
        "advisory_warnings": ["D1_STRONGLY_OPPOSED"] if d1_conflict else [],
        "note": "این تأیید برای ابطال/تغییر جهت سویینگ است؛ به‌تنهایی تضمین برگشت قطعی بازار نیست.",
    }



def _horizon_filter_settings(cycle: str) -> dict[str, float | int]:
    """Independent, environment-tunable sensitivity for Swing and Multi-Day.

    Defaults are deliberately permissive; these settings never alter SCALP.
    """
    horizon = str(cycle or "").upper()
    if horizon not in {"SWING", "MULTI_DAY"}:
        raise ValueError("Only SWING and MULTI_DAY have overlay filter settings.")
    prefix = "ELIA_QUANT_" + horizon
    try:
        min_bars = int(os.environ.get(prefix + "_MIN_BARS", "30"))
    except (TypeError, ValueError, OverflowError):
        min_bars = 30
    try:
        score_min = float(os.environ.get(prefix + "_SCORE_MIN", "0.10"))
    except (TypeError, ValueError, OverflowError):
        score_min = 0.10
    return {
        "min_bars": max(30, min(500, min_bars)),
        "score_min": max(0.0, min(0.95, score_min)),
    }

def _candidate(market: Any, symbol: str, cycle: str, experts: dict[str, dict[str, Any]],
               snapshot: dict[str, Any]) -> dict[str, Any] | None:
    h1, h4, d1 = market.h1, market.h4, market.d1
    settings = _horizon_filter_settings(cycle)
    if cycle == "SWING":
        if len(h1) < int(settings["min_bars"]) or len(h4) < int(settings["min_bars"]):
            return None
        main_bars, aux_bars, holding = h1, h4, 24
        trend_mix = .35 * _num(_trend_expert(h4).get("score")) + .30 * _num(_trend_expert(h1).get("score"))
        if len(d1) >= 30:
            trend_mix += .10 * _num(_trend_expert(d1).get("score"))
        mean_item = _mean_reversion_expert(h1)
        mean_mix = _num(mean_item.get("score")) if mean_item.get("available") else 0.0
        volume_item = _volume_expert(h1)
        macro_item = experts["macro"]
        inter_item = experts["intermarket"]
        combined_experts = {
            "trend": {"available": True, "score": _clamp(trend_mix / .75)},
            "mean_reversion": mean_item,
            "volume": volume_item, "macro": macro_item, "intermarket": inter_item,
        }
        regime = _regime(_trend_expert(h4), _trend_expert(h1))
    else:
        if len(h4) < int(settings["min_bars"]) or len(d1) < int(settings["min_bars"]):
            return None
        main_bars, aux_bars, holding = d1, h4, 5
        t4, td = _trend_expert(h4), _trend_expert(d1)
        trend_mix = .20 * _num(t4.get("score")) + .55 * _num(td.get("score"))
        mean_item = _mean_reversion_expert(d1)
        volume_item = _volume_expert(d1)
        combined_experts = {
            "trend": {"available": True, "score": _clamp(trend_mix / .75)},
            "mean_reversion": mean_item,
            "volume": volume_item, "macro": experts["macro"], "intermarket": experts["intermarket"],
        }
        regime = _regime(t4, td)

    weights = _weights(regime)
    blend = _weighted(combined_experts, weights)
    raw_score = _num(blend["score"])
    # Moderate threshold: disagreement changes score/uncertainty; it is not a
    # unanimous-vote gate. Local trend/reversion remains the essential evidence.
    local_active = any(combined_experts[name].get("available")
                       for name in ("trend", "mean_reversion"))
    if not local_active:
        return None
    direction = "BUY" if raw_score > 0 else "SELL"
    quote = market.ask if direction == "BUY" else market.bid
    price_decimals = 3 if symbol == "USDJPY" else 5
    pip_size = 0.01 if symbol == "USDJPY" else 0.0001
    risk = _risk_plan(main_bars, direction, holding, price_decimals=price_decimals)
    if not risk:
        return None
    spread_price = max(0.0, _num(market.ask) - _num(market.bid))
    spread_to_atr = spread_price / max(_num(risk.get("atr")), 1e-12)
    # Costs soften the score continuously; they do not impose a new hard
    # spread cut-off that could silence otherwise useful Quant setups.
    cost_factor = 1.0 / (1.0 + 0.75 * spread_to_atr)
    score = raw_score * cost_factor
    if abs(score) < float(settings["score_min"]) or abs(score) < 1e-12:
        return None
    # Use executable side for the displayed entry, then recalculate levels from
    # the quote rather than a candle close.
    sign = 1 if direction == "BUY" else -1
    shift = _num(quote) - risk["entry"]
    risk["entry"] = round(_num(quote), price_decimals)
    risk["stop_loss"] = round(risk["stop_loss"] + shift, price_decimals)
    risk["take_profits"] = [round(x + shift, price_decimals) for x in risk["take_profits"]]
    if not (_num(risk["entry"]) > 0 and
            ((direction == "BUY" and risk["stop_loss"] < risk["entry"] < risk["take_profits"][0]) or
             (direction == "SELL" and risk["take_profits"][0] < risk["entry"] < risk["stop_loss"]))):
        return None
    alpha = _clamp(.65 * _num(combined_experts["trend"].get("score")) +
                   .35 * _num(mean_item.get("score")) if mean_item.get("available") else
                   _num(combined_experts["trend"].get("score")))
    beta_parts = [("macro", .60), ("intermarket", .40)]
    beta_active = [(name, weight, _num(combined_experts[name].get("score")))
                   for name, weight in beta_parts if combined_experts[name].get("available")]
    beta = sum(w*s for _, w, s in beta_active) / sum(w for _, w, _ in beta_active) if beta_active else 0.0
    volume = combined_experts["volume"]
    rationale = [
        f"ELIA QUANT MoE · {cycle}; رژیم={regime}",
        f"امتیاز ترکیبی وزن‌دار={score:+.2f}؛ اجماع اجباری خبره‌ها فعال نیست",
        f"Alpha محلی={alpha:+.2f} · Beta کلان/بین‌بازاری={beta:+.2f}",
        f"خبره‌های فعال: {', '.join(blend['active'])}",
        f"عدم‌قطعیت ذاتی={blend['aleatoric_uncertainty']:.2f} · کمبود داده/مدل={blend['epistemic_uncertainty']:.2f}",
        f"SL/TP: {risk['stop_basis']} و {risk['target_basis']}",
    ]
    if volume.get("available"):
        rationale.append(f"Relative Volume={volume.get('relative_volume')}")
    else:
        rationale.append("داده حجم معتبر ارائه نشده؛ خبره حجم از وزن ترکیب کنار گذاشته شد.")
    if combined_experts["macro"].get("available"):
        rationale.append("DXY و خبر صرفاً زمینه وزن‌دارند؛ هیچ‌کدام سیگنال را به‌تنهایی مسدود نمی‌کنند.")
    return {
        "symbol": symbol, "engine": cycle, "cycle": cycle, "direction": direction,
        "entry": risk["entry"], "stop_loss": risk["stop_loss"],
        "take_profits": risk["take_profits"],
        "expires_minutes": 1440 if cycle == "SWING" else 5 * 24 * 60,
        "score": round(2.0 + 3.0 * abs(score), 2),
        "uncertainty": round(max(blend["aleatoric_uncertainty"], blend["epistemic_uncertainty"]), 4),
        "uncertainty_components": {
            "aleatoric": blend["aleatoric_uncertainty"],
            "epistemic": blend["epistemic_uncertainty"],
        },
        "confidence_label": "امتیاز پژوهشی MoE؛ احتمال برد کالیبره‌شده نیست",
        "aligned_with_macro_trend": None,
        "rationale": rationale,
        "invalidation": "ابطال ساختار اخیر قیمت یا لمس حد ضرر",
        "alternative_scenario": "در صورت تغییر رژیم یا تضعیف امتیاز خبره‌ها، سناریوی مخالف بازبینی شود.",
        "cost_pips": round(max(0.0, (_num(market.ask)-_num(market.bid))/pip_size), 3),
        "pip_size": pip_size, "price_decimals": price_decimals,
        "status": "ACTIVE",
        "reversal_confirmation": (_swing_reversal_confirmation(market, direction)
                                  if cycle == "SWING" else None),
        "source": "QUANT_FX_MOE",
        "model_version": MODEL_VERSION, "execution_enabled": False,
        "moe": {"score": score, "raw_score": round(raw_score, 4), "cost_factor": round(cost_factor, 4),
                "spread_to_atr": round(spread_to_atr, 4), "regime": regime,
                "filter_settings": settings, "active_experts": blend["active"],
                "coverage": blend["coverage"], "aleatoric_uncertainty": blend["aleatoric_uncertainty"],
                "epistemic_uncertainty": blend["epistemic_uncertainty"],
                "expert_scores": {k: v.get("score") for k, v in combined_experts.items()},
                "meta_learner": "REGIME_WEIGHTED_PRIOR_NOT_OUTCOME_TRAINED",
                "alpha": round(alpha, 4), "beta": round(beta, 4),
                "risk": risk},
    }


def enrich_fx_moe(market: Any, result: dict[str, Any], snapshot: dict[str, Any],
                  news_context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Attach FX experts and add non-duplicating Quant-only swing/multi-day candidates."""
    symbol = str(getattr(market, "symbol", "")).upper().replace("/", "")
    if symbol not in SUPPORTED:
        return {"state": "UNSUPPORTED_SYMBOL", "symbol": symbol,
                "execution_enabled": False, "signals_added": 0}
    if _num(getattr(market, "bid", 0)) <= 0 or _num(getattr(market, "ask", 0)) <= _num(getattr(market, "bid", 0)):
        return {"state": "WAIT", "reason": "quote_invalid", "symbol": symbol,
                "execution_enabled": False, "signals_added": 0}
    if _num(getattr(market, "data_age_seconds", 1e9)) > 90:
        return {"state": "WAIT", "reason": "quote_stale", "symbol": symbol,
                "execution_enabled": False, "signals_added": 0}
    news_context = dict(news_context or {})
    news_context["now_ms"] = _num(snapshot.get("now_ms"))
    h1, h4, d1 = market.h1, market.h4, market.d1
    trend = {
        "H1": _trend_expert(h1), "H4": _trend_expert(h4), "D1": _trend_expert(d1)
    }
    mean_rev = {
        "H1": _mean_reversion_expert(h1), "H4": _mean_reversion_expert(h4), "D1": _mean_reversion_expert(d1)
    }
    dxy = (snapshot.get("dxy") or {}) if isinstance(snapshot.get("dxy"), dict) else {}
    experts = {
        "trend": trend, "mean_reversion": mean_rev,
        "volume": {"H1": _volume_expert(h1), "D1": _volume_expert(d1)},
        "macro": _macro_expert(market, news_context),
        "intermarket": _intermarket_expert(h1, dxy.get("bars")),
    }
    diagnostics = {
        "version": MODEL_VERSION, "pair_scope": sorted(SUPPORTED),
        "regime": _regime(trend["H4"], trend["H1"]),
        "experts": experts,
        "alpha_beta": {
            "alpha": round(_clamp(.65 * _num(trend["H4"].get("score")) +
                                  .35 * _num(mean_rev["H1"].get("score"))), 4),
            "beta": experts["macro"].get("score"),
        },
        "uncertainty": {
            "trend_expert_dispersion": round(sqrt(sum(
                (_num(x.get("score")) - mean([_num(y.get("score")) for y in trend.values() if y.get("available")]))**2
                for x in trend.values() if x.get("available")
            ) / max(1, sum(1 for x in trend.values() if x.get("available")))), 4),
            "epistemic_missing_experts": [name for name, item in (
                ("volume", experts["volume"]["H1"]), ("macro", experts["macro"]),
                ("intermarket", experts["intermarket"])) if not item.get("available")],
        },
        "causal_diagnostics": causal_diagnostics(h1, dxy.get("bars")),
        "meta_learner": {"state": "REGIME_ADAPTIVE_PRIORS",
                         "training_status": "NO_REVIEWED_OUTCOME_FIT",
                         "note": "وزن‌ها با رژیم تغییر می‌کنند؛ تا جمع‌آوری نتیجهٔ معاملات، آموزش آنلاین انجام نشده است."},
        "signal_filters": "No unanimous-expert gate; DXY/news disagreement is advisory only.",
        "horizon_filter_settings": {
            "SWING": _horizon_filter_settings("SWING"),
            "MULTI_DAY": _horizon_filter_settings("MULTI_DAY"),
            "SCALP": "UNCHANGED_BASELINE_ENGINE",
        },
        "execution_enabled": False,
    }
    added = []
    existing = {str(x.get("engine") or x.get("cycle") or "").upper()
                for x in (result.get("signals") or []) if isinstance(x, dict)}
    for cycle in ("SWING", "MULTI_DAY"):
        if cycle in existing:
            continue
        candidate = _candidate(market, symbol, cycle, experts, snapshot)
        if candidate:
            result.setdefault("signals", []).append(candidate)
            added.append(candidate)
            existing.add(cycle)
    diagnostics["signals_added"] = len(added)
    diagnostics["added_cycles"] = [x["engine"] for x in added]
    diagnostics["execution_enabled"] = False
    return diagnostics
