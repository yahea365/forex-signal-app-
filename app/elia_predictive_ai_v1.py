"""Independent research-only predictive AI: direction, reversal risk and abstention."""
from __future__ import annotations
from math import exp, log, sqrt
import time
from datetime import datetime, timezone

MODEL_VERSION = "elia-predictive-ai-v1.1-mtf"
HORIZONS = {"30m": ("M15", 2), "4h": ("M15", 16), "24h": ("H4", 6)}
FEATURE_LOOKBACK = 32
MIN_TRAIN_SAMPLES = 140
MIN_TRAIN_END = 90
MIN_VALIDATION_SAMPLES = 25
TIMEFRAME_MS = {"M15": 900_000, "H4": 14_400_000}
CLASSES = ("DOWN", "FLAT", "UP")

def _minimum_rows_for_horizon(horizon: int) -> int:
    """Minimum bars for the purged chronological train/validation split."""
    labelled = MIN_TRAIN_SAMPLES
    while labelled < 10000:
        split = max(MIN_TRAIN_END + int(horizon), int(labelled * 0.78))
        train_end = split - int(horizon)
        validation_count = labelled - split
        if train_end >= MIN_TRAIN_END and validation_count >= MIN_VALIDATION_SAMPLES:
            return FEATURE_LOOKBACK + int(horizon) + labelled
        labelled += 1
    raise ValueError("horizon requires an unsupported amount of history")


MIN_BARS_BY_HORIZON = {
    label: _minimum_rows_for_horizon(steps) for label, (_, steps) in HORIZONS.items()
}
MIN_BARS = min(MIN_BARS_BY_HORIZON.values())


def _sigmoid(x):
    x = max(-30.0, min(30.0, x))
    return 1.0 / (1.0 + exp(-x))


def _softmax(z):
    m = max(z)
    e = [exp(max(-30.0, min(30.0, v - m))) for v in z]
    s = sum(e) or 1.0
    return [v / s for v in e]


def _rsi(values, period=14):
    changes = [values[i] - values[i-1] for i in range(max(1, len(values)-period), len(values))]
    gains = sum(max(0.0, x) for x in changes)
    losses = sum(max(0.0, -x) for x in changes)
    if losses <= 1e-12:
        return 100.0 if gains > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + gains / losses)


def _features(rows, i):
    closes = [r[3] for r in rows[:i+1]]
    highs = [r[1] for r in rows[:i+1]]
    lows = [r[2] for r in rows[:i+1]]
    opens = [r[0] for r in rows[:i+1]]
    c = closes[-1]
    def ret(n):
        return c / closes[-n-1] - 1.0 if len(closes) > n and closes[-n-1] else 0.0
    ranges = [(highs[j]-lows[j])/closes[j] for j in range(max(0,len(closes)-20),len(closes)) if closes[j]>0]
    atr = sum(ranges)/len(ranges) if ranges else 0.0
    recent = ranges[-5:] or [atr]
    prior = ranges[:-5] or ranges or [atr]
    vol_ratio = (sum(recent)/len(recent)) / max(sum(prior)/len(prior), 1e-8)
    ma_fast = sum(closes[-8:])/min(8,len(closes))
    ma_slow = sum(closes[-32:])/min(32,len(closes))
    candle_range = max(highs[-1]-lows[-1], 1e-12)
    body = (c-opens[-1])/candle_range
    upper_wick = (highs[-1]-max(c,opens[-1]))/candle_range
    lower_wick = (min(c,opens[-1])-lows[-1])/candle_range
    return [ret(1),ret(2),ret(4),ret(8),ret(16),ret(32),
            (ma_fast/ma_slow-1.0) if ma_slow else 0.0,
            (_rsi(closes)-50.0)/50.0, atr, vol_ratio, body,
            upper_wick,lower_wick,(c-lows[-1])/candle_range-0.5]


def _rows(snapshot, symbol, timeframe="M15"):
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get(timeframe))
    parsed = {}
    if not isinstance(raw, list):
        return [], []
    interval_ms = TIMEFRAME_MS.get(timeframe)
    if not interval_ms:
        return [], []
    for r in raw:
        try:
            ts = int(r.get("ts", r.get("timestamp")))
            o, h, l, c = (float(r[k]) for k in ("open", "high", "low", "close"))
            if ts > 0 and min(o, h, l, c) > 0 and h >= max(o, l, c) and l <= min(o, h, c):
                parsed[ts] = (o, h, l, c)
        except (TypeError, ValueError, KeyError, OverflowError, AttributeError):
            continue
    ordered = sorted(parsed.items())
    tail = []
    for item in reversed(ordered):
        if tail:
            newer_ts, older_ts = tail[-1][0], item[0]
            gap_ms = newer_ts - older_ts
            older_dt = datetime.fromtimestamp(older_ts / 1000, tz=timezone.utc)
            newer_dt = datetime.fromtimestamp(newer_ts / 1000, tz=timezone.utc)
            near_interval = abs(gap_ms - interval_ms) <= 2000
            if timeframe == "D1":
                session_gap = (
                    older_dt.weekday() == 4 and newer_dt.weekday() in (0, 1)
                    and 36 * 3600000 <= gap_ms <= 5 * 86400000
                )
            elif timeframe == "H4":
                # H4 data may reopen late on Sunday or after a long FX holiday.
                session_gap = (
                    older_dt.weekday() == 4 and newer_dt.weekday() in (6, 0, 1)
                    and 36 * 3600000 <= gap_ms <= 5 * 86400000
                )
            else:
                session_gap = (
                    older_dt.weekday() == 4 and newer_dt.weekday() in (6, 0)
                    and 36 * 3600000 <= gap_ms <= 72 * 3600000
                )
            if not (near_interval or session_gap):
                break
        tail.append(item)
    tail.reverse()
    return [x[1] for x in tail], [x[0] for x in tail]

def _label(rows, i, horizon):
    c=rows[i][3]
    future=rows[i+horizon][3]
    ranges=[(r[1]-r[2])/r[3] for r in rows[max(0,i-19):i+1] if r[3]>0]
    atr=sum(ranges)/len(ranges) if ranges else 0.0001
    move=future/c-1.0
    threshold=max(atr*sqrt(horizon)*0.12,0.00004)
    return 2 if move>threshold else (0 if move < -threshold else 1)


def _fit_softmax(xs, ys, steps=180, lr=0.16, reg=0.025):
    n=len(xs); d=len(xs[0]); means=[sum(x[j] for x in xs)/n for j in range(d)]
    scales=[]
    for j in range(d):
        v=sum((x[j]-means[j])**2 for x in xs)/n
        scales.append(sqrt(v) if v>1e-12 else 1.0)
    z=[[((v-means[j])/scales[j]) for j,v in enumerate(x)] for x in xs]
    w=[[0.0]*(d+1) for _ in range(3)]
    for step in range(steps):
        grad=[[0.0]*(d+1) for _ in range(3)]
        for x,y in zip(z,ys):
            xx=[1.0]+x
            p=_softmax([sum(w[k][j]*xx[j] for j in range(d+1)) for k in range(3)])
            for k in range(3):
                err=p[k]-(1.0 if y==k else 0.0)
                for j,v in enumerate(xx):
                    grad[k][j]+=err*v
        rate=lr/(1.0+step/180.0)
        for k in range(3):
            for j in range(d+1):
                g=grad[k][j]/n+(reg*w[k][j] if j else 0.0)
                w[k][j]-=rate*g
    return {"means":means,"scales":scales,"weights":w}


def _predict(model, x):
    z=[(v-model["means"][j])/model["scales"][j] for j,v in enumerate(x)]
    xx=[1.0]+z
    return _softmax([sum(w[j]*xx[j] for j in range(len(xx))) for w in model["weights"]])


def _direction_model(rows, horizon):
    # Features use at most 32 past bars. Labels are created at their origin,
    # and the last chronological segment is held out with horizon purging.
    start = FEATURE_LOOKBACK
    end = len(rows) - horizon
    xs, ys = [], []
    for i in range(start, end):
        xs.append(_features(rows, i))
        ys.append(_label(rows, i, horizon))
    if len(xs) < MIN_TRAIN_SAMPLES:
        return None
    split = max(MIN_TRAIN_END + horizon, int(len(xs) * 0.78))
    train_end = split - horizon
    validation_count = len(xs) - split
    if train_end < MIN_TRAIN_END or validation_count < MIN_VALIDATION_SAMPLES:
        return None
    validation_model = _fit_softmax(xs[:train_end], ys[:train_end], steps=120)
    val_pred = [_predict(validation_model, x) for x in xs[split:]]
    val_acc = sum(max(range(3), key=lambda k: p[k]) == y
                  for p, y in zip(val_pred, ys[split:])) / validation_count
    counts = [ys[split:].count(k) for k in range(3)]
    majority = max(counts) / validation_count
    model = _fit_softmax(xs, ys)
    return model, val_acc, majority, train_end, validation_count

def _reversal_probability(rows):
    f=_features(rows,len(rows)-1)
    # Transparent early-warning score; this is a heuristic risk estimate,
    # not a calibrated probability of a reversal.
    rsi=f[7]*50+50
    momentum=f[2]
    short=f[0]
    extension=abs(f[6])
    opposing_wick=max(f[11] if momentum>0 else f[12],0.0)
    deceleration=(momentum>0 and short<0) or (momentum<0 and short>0)
    score=-2.0
    score += min(extension*55,1.2)
    score += min(opposing_wick*1.5,0.9)
    score += 0.65 if deceleration else 0.0
    score += 0.45 if (momentum>0.004 and rsi>68) or (momentum < -0.004 and rsi<32) else 0.0
    return _sigmoid(score), {"rsi14":round(rsi,1),"momentum4":round(momentum*100,3),
                             "opposing_wick_ratio":round(opposing_wick,3)}


def _volatility_range(rows,horizon):
    f=_features(rows,len(rows)-1)
    atr=f[8]
    # Range estimate is a scale estimate, not a directional target.
    return max(0.0,atr*sqrt(horizon)*1.35*100.0)


def predict_symbol(snapshot, symbol):
    data = {}
    for timeframe in ("M15", "H4"):
        rows, stamps = _rows(snapshot, symbol, timeframe)
        if len(rows) > 900:
            rows, stamps = rows[-900:], stamps[-900:]
        data[timeframe] = (rows, stamps)

    horizon_readiness = {}
    for label, (timeframe, _steps) in HORIZONS.items():
        rows, _stamps = data[timeframe]
        required = MIN_BARS_BY_HORIZON[label]
        horizon_readiness[label] = {
            "timeframe": timeframe,
            "bars_used": len(rows),
            "bars_required": required,
            "ready": len(rows) >= required,
        }

    m15_rows, m15_stamps = data["M15"]
    h4_rows, h4_stamps = data["H4"]
    if not m15_rows and not h4_rows:
        return {"symbol": symbol, "state": "WAIT",
                "reason": "هیچ کندل بسته M15 یا H4 معتبر موجود نیست.",
                "bars_used": 0, "bars_used_by_timeframe": {"M15": 0, "H4": 0},
                "horizons": {}, "horizon_readiness": horizon_readiness,
                "execution_enabled": False}

    now_ms = int(time.time() * 1000)
    reversal, rev_details = _reversal_probability(m15_rows) if len(m15_rows) >= 120 else (None, {})
    out = {}
    eligible_count = 0

    for label, (timeframe, horizon) in HORIZONS.items():
        rows, stamps = data[timeframe]
        required = MIN_BARS_BY_HORIZON[label]
        interval_ms = TIMEFRAME_MS[timeframe]
        if len(rows) < required:
            out[label] = {
                "state": "WAIT",
                "timeframe": timeframe,
                "reason": f"تاریخچه پیوسته {timeframe} کافی نیست: {len(rows)} از {required} کندل لازم است.",
                "bars_used": len(rows), "bars_required": required,
            }
            continue

        as_of_ms = stamps[-1] + interval_ms
        age = now_ms - as_of_ms
        max_age = 3600000 if timeframe == "M15" else 12 * 3600000
        if age < -300000 or age > max_age:
            out[label] = {
                "state": "WAIT", "timeframe": timeframe,
                "reason": f"آخرین کندل بسته {timeframe} قدیمی یا زمان آن نامعتبر است.",
                "bars_used": len(rows), "bars_required": required,
            }
            continue

        eligible_count += 1
        fitted = _direction_model(rows, horizon)
        if not fitted:
            out[label] = {
                "state": "WAIT", "timeframe": timeframe,
                "reason": "نمونه کافی برای آموزش و آزمون زمانی پاک‌سازی‌شده وجود ندارد.",
                "bars_used": len(rows), "bars_required": required,
            }
            continue

        model, val_acc, baseline, train_n, validation_n = fitted
        p = _predict(model, _features(rows, len(rows) - 1))
        order = sorted(range(3), key=lambda k: p[k], reverse=True)
        top = p[order[0]]
        # Predictions are scenario outputs, not trade signals. Direction is
        # named only when probability and purged holdout both clear a margin.
        reliable = top >= 0.55 and val_acc >= baseline + 0.05
        direction = CLASSES[order[0]] if reliable else "UNCERTAIN"
        ranges = [(r[1] - r[2]) / r[3] for r in rows[-20:] if r[3] > 0]
        atr = sum(ranges) / len(ranges) if ranges else 0.0001
        flat_threshold = rows[-1][3] * max(atr * sqrt(horizon) * 0.12, 0.00004)
        out[label] = {
            "state": "PREDICTION" if reliable else "SILENCE",
            "timeframe": timeframe,
            "direction": direction,
            "probability_down_pct": round(p[0] * 100, 1),
            "probability_flat_pct": round(p[1] * 100, 1),
            "probability_up_pct": round(p[2] * 100, 1),
            "validation_accuracy_pct": round(val_acc * 100, 1),
            "validation_baseline_pct": round(baseline * 100, 1),
            "training_samples": train_n,
            "validation_samples": validation_n,
            "labelled_samples": train_n + validation_n,
            "bars_used": len(rows),
            "bars_required": required,
            "range_estimate_pct_1sigma": round(_volatility_range(rows, horizon), 3),
            # Per-horizon origin metadata lets the calibration ledger resolve
            # 24h H4 forecasts against the correct M15 outcome timestamp.
            "as_of_ms": as_of_ms,
            "last_close": rows[-1][3],
            "flat_threshold": flat_threshold,
            "reason": "مدل از آستانه اطمینان و آزمون زمانی عبور کرد." if reliable else
                      "احتمال‌ها نمایش داده می‌شوند، اما مدل در آزمون زمانی مزیت کافی نداشت؛ توصیه معاملاتی صادر نمی‌شود.",
            "calibration": "UNCALIBRATED",
        }

    has_prediction = any(v.get("state") == "PREDICTION" for v in out.values())
    state = "AVAILABLE" if has_prediction else ("SILENCE" if eligible_count else "WAIT")
    reason = ("حداقل یک افق از آزمون زمانی عبور کرد." if has_prediction else
              "داده کافی برای هیچ افق پیش‌بینی وجود ندارد." if not eligible_count else
              "داده کافی است؛ توزیع احتمالات موجود است، اما مدل در آزمون زمانی مزیت کافی نداشت.")
    latest_candidates = ([m15_stamps[-1] + TIMEFRAME_MS["M15"]] if m15_stamps else []) + (
        [h4_stamps[-1] + TIMEFRAME_MS["H4"]] if h4_stamps else []
    )
    latest_as_of = max(latest_candidates)
    return {
        "symbol": symbol, "state": state, "reason": reason,
        "bars_used": len(m15_rows),
        "bars_used_by_timeframe": {"M15": len(m15_rows), "H4": len(h4_rows)},
        "as_of_ms": latest_as_of,
        "horizon_readiness": horizon_readiness,
        "reversal_risk_pct": round(reversal * 100, 1) if reversal is not None else None,
        "reversal_method": "heuristic_early_warning_uncalibrated",
        "reversal_is_calibrated_probability": False,
        "reversal_inputs": rev_details,
        "horizons": out, "execution_enabled": False,
    }

def predictive_ai_snapshot(snapshot):
    if not isinstance(snapshot,dict):
        return {"engine":MODEL_VERSION,"state":"WAIT","symbols":{},"execution_enabled":False}
    symbols={s:predict_symbol(snapshot,s) for s in ("EURUSD","GBPUSD")}
    ready=any(x["state"]=="AVAILABLE" for x in symbols.values())
    all_wait=all(x["state"]=="WAIT" for x in symbols.values())
    overall_state="AVAILABLE" if ready else ("WAIT" if all_wait else "SILENCE")
    overall_reason=("حداقل یک افق از آزمون زمانی عبور کرد." if ready else
                    "تاریخچه پیوسته برای افق‌های پیش‌بینی کافی نیست." if all_wait else
                    "داده کافی است، اما مدل در آزمون زمانی مزیت قابل اتکا نشان نداد.")
    return {"engine":MODEL_VERSION,"state":overall_state,"reason":overall_reason,
      "symbols":symbols,"horizons":list(HORIZONS),
      "capabilities":["direction_before_move","early_reversal_risk","abstain_when_uncertain"],
      "model":"multinomial_logistic_regression_with_l2_shrinkage",
      "validation":"chronological_holdout_against_majority_baseline",
      "execution_enabled":False,
      "warning":"احتمال‌ها هنوز کالیبره نشده‌اند؛ احتمال برد معامله نیستند. ریسک برگشت یک هشدار اکتشافی است، نه احتمال آماری کالیبره‌شده."}
