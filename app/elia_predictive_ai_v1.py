"""Independent research-only predictive AI: direction, reversal risk and abstention."""
from __future__ import annotations
from math import exp, log, sqrt
import time
from datetime import datetime, timezone

MODEL_VERSION = "elia-predictive-ai-v1.0"
HORIZONS = {"30m": 2, "4h": 16, "24h": 96}
MIN_TRAIN_SAMPLES = 180
MIN_BARS = 246
CLASSES = ("DOWN", "FLAT", "UP")

def _minimum_rows_for_horizon(horizon: int) -> int:
    """Minimum continuous bars for the purged chronological holdout.

    Requires >=180 labelled examples, >=120 pre-validation training examples
    after purging the horizon overlap, and >=35 validation examples.
    """
    labelled = MIN_TRAIN_SAMPLES
    while labelled < 10000:
        split = max(120, int(labelled * 0.78))
        train_end = split - int(horizon)
        validation_count = labelled - split
        if train_end >= 120 and validation_count >= 35:
            return 64 + int(horizon) + labelled
        labelled += 1
    raise ValueError("horizon requires an unsupported amount of history")


MIN_BARS_BY_HORIZON = {
    label: _minimum_rows_for_horizon(steps) for label, steps in HORIZONS.items()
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


def _rows(snapshot, symbol):
    raw = (((snapshot.get("bars") or {}).get(symbol) or {}).get("M15"))
    parsed = {}
    if not isinstance(raw, list):
        return [], []
    for r in raw:
        try:
            ts = int(r.get("ts", r.get("timestamp")))
            o,h,l,c = (float(r[k]) for k in ("open","high","low","close"))
            if ts > 0 and min(o,h,l,c)>0 and h>=max(o,l,c) and l<=min(o,h,c):
                parsed[ts]=(o,h,l,c)
        except (TypeError,ValueError,KeyError,OverflowError,AttributeError):
            continue
    ordered=sorted(parsed.items())
    # Use the latest uninterrupted M15 run. Weekend/session gaps are not bridged.
    tail=[]
    for item in reversed(ordered):
        if tail:
            newer_ts = tail[-1][0]
            older_ts = item[0]
            gap_ms = newer_ts - older_ts
            # Provider timestamps may differ by a few milliseconds. Permit a
            # small tolerance, but never silently bridge an intraday outage.
            near_m15 = abs(gap_ms - 900000) <= 2000
            older_dt = datetime.fromtimestamp(older_ts / 1000, tz=timezone.utc)
            newer_dt = datetime.fromtimestamp(newer_ts / 1000, tz=timezone.utc)
            # FX market weekend closure: Friday close to Sunday reopen only.
            weekend_reopen = (
                older_dt.weekday() == 4 and newer_dt.weekday() == 6
                and 36 * 3600000 <= gap_ms <= 72 * 3600000
            )
            if not (near_m15 or weekend_reopen):
                break
        tail.append(item)
    tail.reverse()
    return [x[1] for x in tail],[x[0] for x in tail]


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
    # Every training feature/label pair is constructed using only information
    # available at its origin; the last chronological quarter is held out.
    start=64
    end=len(rows)-horizon
    xs=[]; ys=[]
    for i in range(start,end):
        xs.append(_features(rows,i)); ys.append(_label(rows,i,horizon))
    if len(xs)<180:
        return None
    split=max(120,int(len(xs)*0.78))
    # Purge the overlap window: training labels whose future horizon reaches
    # into the validation period must not be used to fit the validation model.
    train_end=split-horizon
    if train_end<120 or len(xs)-split<35:
        return None
    validation_model=_fit_softmax(xs[:train_end],ys[:train_end],steps=120)
    val_pred=[_predict(validation_model,x) for x in xs[split:]]
    val_acc=sum(max(range(3),key=lambda k:p[k])==y for p,y in zip(val_pred,ys[split:]))/len(ys[split:])
    counts=[ys[split:].count(k) for k in range(3)]
    majority=max(counts)/len(ys[split:])
    model=_fit_softmax(xs,ys)
    return model,val_acc,majority,len(xs)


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


def predict_symbol(snapshot,symbol):
    rows,stamps=_rows(snapshot,symbol)
    # Bound CPU cost while retaining a substantial recent chronological sample.
    # Do this before checking horizon requirements so the requirements match
    # the actual data used to train and validate the model.
    if len(rows) > 900:
        rows, stamps = rows[-900:], stamps[-900:]
    horizon_readiness = {
        label: {
            "bars_used": len(rows),
            "bars_required": required,
            "ready": len(rows) >= required,
        }
        for label, required in MIN_BARS_BY_HORIZON.items()
    }
    if not rows:
        return {"symbol":symbol,"state":"WAIT","reason":"هیچ کندل پیوسته M15 معتبر موجود نیست.",
                "bars_used":0,"horizons":{},"horizon_readiness":horizon_readiness,
                "execution_enabled":False}
    age=int(time.time()*1000)-stamps[-1]
    if age < -300000 or age > 3600000:
        return {"symbol":symbol,"state":"WAIT","reason":"آخرین کندل قدیمی یا زمان آن نامعتبر است.",
                "bars_used":len(rows),"horizons":{},"horizon_readiness":horizon_readiness,
                "execution_enabled":False}

    reversal,rev_details=_reversal_probability(rows) if len(rows)>=120 else (None,{})
    out={}
    eligible_count=0
    for label,horizon in HORIZONS.items():
        required=MIN_BARS_BY_HORIZON[label]
        if len(rows)<required:
            out[label]={
                "state":"WAIT",
                "reason":f"تاریخچه پیوسته کافی نیست: {len(rows)} از {required} کندل M15 لازم است.",
                "bars_used":len(rows),"bars_required":required,
            }
            continue
        eligible_count+=1
        fitted=_direction_model(rows,horizon)
        if not fitted:
            out[label]={"state":"WAIT","reason":"نمونه کافی برای آموزش و آزمون زمانیِ پاک‌سازی‌شده وجود ندارد.",
                        "bars_used":len(rows),"bars_required":required}
            continue
        model,val_acc,baseline,n=fitted
        p=_predict(model,_features(rows,len(rows)-1))
        order=sorted(range(3),key=lambda k:p[k],reverse=True)
        top=p[order[0]]
        # Abstain when uncertainty is high or recent walk-forward validation
        # fails to beat a simple majority-class baseline by a small margin.
        reliable=(top>=0.48 and (val_acc>=baseline+0.015))
        direction=CLASSES[order[0]] if reliable else "UNCERTAIN"
        out[label]={"state":"PREDICTION" if reliable else "SILENCE",
          "direction":direction,"probability_down_pct":round(p[0]*100,1),
          "probability_flat_pct":round(p[1]*100,1),"probability_up_pct":round(p[2]*100,1),
          "validation_accuracy_pct":round(val_acc*100,1),"validation_baseline_pct":round(baseline*100,1),
          "training_samples":n,"bars_required":required,
          "range_estimate_pct_1sigma":round(_volatility_range(rows,horizon),3),
          "reason":"مدل از آستانه اطمینان و خط‌پایه آزمون عبور کرد." if reliable else "بازار نامطمئن است یا مدل در آزمون زمانی برتری کافی نداشته؛ سیگنال صادر نمی‌شود.",
          "calibration":"UNCALIBRATED"}
    has_prediction=any(v.get("state")=="PREDICTION" for v in out.values())
    state="AVAILABLE" if has_prediction else ("SILENCE" if eligible_count else "WAIT")
    reason=("حداقل یک افق از آزمون زمانی عبور کرد." if has_prediction else
            "داده کافی برای هیچ افق پیش‌بینی وجود ندارد." if not eligible_count else
            "داده کافی است، اما مدل در آزمون زمانی مزیت قابل اتکا نشان نداد.")
    return {"symbol":symbol,"state":state,"reason":reason,
      "bars_used":len(rows),"as_of_ms":stamps[-1],"horizon_readiness":horizon_readiness,
      "reversal_risk_pct":round(reversal*100,1) if reversal is not None else None,
      "reversal_method":"heuristic_early_warning_uncalibrated",
      "reversal_is_calibrated_probability":False,"reversal_inputs":rev_details,
      "horizons":out,"execution_enabled":False}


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
