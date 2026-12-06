"""Steps 61-70: advanced market diagnostics and research risk controls.

Research-only. This module does not emit executable signals or place orders.
All candle-based diagnostics assume input rows are CLOSED candles in chronological
order. It deliberately fails closed on malformed data.
"""
from __future__ import annotations

from typing import Any
import math
import statistics


def _finite(x: Any) -> bool:
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


def validate_ohlc_rows(rows: list[dict[str, Any]], *, min_rows: int = 1) -> list[dict[str, float | int]]:
    if not isinstance(rows, list) or len(rows) < min_rows:
        raise ValueError("insufficient candle rows")
    out: list[dict[str, float | int]] = []
    prev_ts = None
    for row in rows:
        try:
            ts = int(row["ts"])
            o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError):
            raise ValueError("malformed OHLC row")
        if not all(_finite(v) for v in (o, h, l, c)):
            raise ValueError("non-finite OHLC")
        if h < max(o, c, l) or l > min(o, c, h):
            raise ValueError("invalid OHLC envelope")
        if prev_ts is not None and ts <= prev_ts:
            raise ValueError("timestamps must be strictly increasing")
        if row.get("complete", True) is not True:
            raise ValueError("only closed candles are eligible")
        out.append({"ts": ts, "open": o, "high": h, "low": l, "close": c})
        prev_ts = ts
    return out


def true_ranges(rows: list[dict[str, Any]]) -> list[float]:
    rows = validate_ohlc_rows(rows)
    out = []
    prev_close = float(rows[0]["close"])
    for i, row in enumerate(rows):
        high, low = float(row["high"]), float(row["low"])
        out.append(high - low if i == 0 else max(high-low, abs(high-prev_close), abs(low-prev_close)))
        prev_close = float(row["close"])
    return out


def atr_value(rows: list[dict[str, Any]], period: int = 14) -> float:
    if period < 2:
        raise ValueError("ATR period must be >= 2")
    tr = true_ranges(rows)
    if len(tr) < period:
        raise ValueError("insufficient rows for ATR")
    # Wilder-style recursive smoothing, initialized with the first period mean.
    value = sum(tr[:period]) / period
    for x in tr[period:]:
        value = (value * (period - 1) + x) / period
    return value


def rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    if period < 2 or len(closes) <= period or not all(_finite(x) for x in closes):
        raise ValueError("invalid RSI input")
    out: list[float | None] = [None] * len(closes)
    gains = [max(float(closes[i])-float(closes[i-1]), 0.0) for i in range(1, period+1)]
    losses = [max(float(closes[i-1])-float(closes[i]), 0.0) for i in range(1, period+1)]
    avg_gain, avg_loss = sum(gains)/period, sum(losses)/period

    def value(g: float, l: float) -> float:
        if l == 0:
            return 100.0 if g > 0 else 50.0
        return 100.0 - 100.0/(1.0 + g/l)

    out[period] = value(avg_gain, avg_loss)
    for i in range(period+1, len(closes)):
        delta = float(closes[i])-float(closes[i-1])
        avg_gain = (avg_gain*(period-1)+max(delta, 0.0))/period
        avg_loss = (avg_loss*(period-1)+max(-delta, 0.0))/period
        out[i] = value(avg_gain, avg_loss)
    return out


def _pivots(values: list[float], left: int, right: int, high: bool) -> list[dict[str, int | float]]:
    if left < 1 or right < 1:
        raise ValueError("pivot windows must be positive")
    found = []
    for i in range(left, len(values)-right):
        v = values[i]
        before = values[i-left:i]
        after = values[i+1:i+right+1]
        ok = (all(v > x for x in before) and all(v >= x for x in after)) if high else (
            all(v < x for x in before) and all(v <= x for x in after))
        if ok:
            found.append({"index": i, "value": v, "confirmed_at": i+right})
    return found


def rsi_divergence(rows: list[dict[str, Any]], period: int = 14, left: int = 2, right: int = 2) -> dict[str, Any]:
    """Regular divergence from confirmed price pivots; not a standalone entry signal."""
    rows = validate_ohlc_rows(rows, min_rows=period+left+right+3)
    closes = [float(r["close"]) for r in rows]
    rsi = rsi_series(closes, period)
    lows = _pivots([float(r["low"]) for r in rows], left, right, False)
    highs = _pivots([float(r["high"]) for r in rows], left, right, True)
    bull = bear = False
    if len(lows) >= 2:
        a, b = lows[-2:]
        bull = (b["value"] < a["value"] and rsi[int(b["index"])] is not None
                and rsi[int(a["index"])] is not None and rsi[int(b["index"])] > rsi[int(a["index"])] )
    if len(highs) >= 2:
        a, b = highs[-2:]
        bear = (b["value"] > a["value"] and rsi[int(b["index"])] is not None
                and rsi[int(a["index"])] is not None and rsi[int(b["index"])] < rsi[int(a["index"])] )
    state = "BULLISH_REGULAR" if bull and not bear else "BEARISH_REGULAR" if bear and not bull else (
        "CONFLICTING" if bull and bear else "NONE")
    return {"state": state, "bullish": bull, "bearish": bear,
            "last_pivot_confirmation_index": max(
                [int(x["confirmed_at"]) for x in lows[-1:]+highs[-1:]], default=None),
            "warning": "Divergence is contextual evidence, not a timing guarantee."}


def liquidity_sweep(rows: list[dict[str, Any]], *, left: int = 2, right: int = 2,
                    min_wick_atr: float = 0.10) -> dict[str, Any]:
    """Detect last closed candle sweeping and reclaiming a previously confirmed pivot."""
    rows = validate_ohlc_rows(rows, min_rows=left+right+5)
    if not _finite(min_wick_atr) or min_wick_atr < 0:
        raise ValueError("invalid wick threshold")
    atr = atr_value(rows)
    highs = _pivots([float(r["high"]) for r in rows[:-1]], left, right, True)
    lows = _pivots([float(r["low"]) for r in rows[:-1]], left, right, False)
    last = rows[-1]
    resistance = float(highs[-1]["value"]) if highs else None
    support = float(lows[-1]["value"]) if lows else None
    up = resistance is not None and float(last["high"]) > resistance and float(last["close"]) < resistance and (
        float(last["high"])-max(float(last["open"]), float(last["close"])) >= min_wick_atr*atr)
    down = support is not None and float(last["low"]) < support and float(last["close"]) > support and (
        min(float(last["open"]), float(last["close"]))-float(last["low"]) >= min_wick_atr*atr)
    return {"state": "BOTH" if up and down else "BUY_SIDE_SWEEP" if up else "SELL_SIDE_SWEEP" if down else "NONE",
            "swept_high": resistance if up else None, "swept_low": support if down else None,
            "confirmed_pivot_only": True}


def supply_demand_zones(rows: list[dict[str, Any]], *, left: int = 2, right: int = 2,
                        zone_atr_width: float = 0.20) -> dict[str, list[dict[str, Any]]]:
    """Create modest pivot-anchored research zones; zones are not institutional order blocks."""
    rows = validate_ohlc_rows(rows, min_rows=left+right+5)
    if not _finite(zone_atr_width) or zone_atr_width <= 0:
        raise ValueError("zone width must be positive")
    atr = atr_value(rows)
    highs = _pivots([float(r["high"]) for r in rows], left, right, True)
    lows = _pivots([float(r["low"]) for r in rows], left, right, False)
    width = atr*zone_atr_width
    def make(items, kind):
        result=[]
        for p in items[-8:]:
            center=float(p["value"])
            result.append({"type":kind, "low":round(center-width/2, 8),
                           "high":round(center+width/2, 8), "center":round(center, 8),
                           "pivot_index":int(p["index"]), "confirmed_at":int(p["confirmed_at"])})
        return result
    return {"supply": make(highs, "SUPPLY"), "demand": make(lows, "DEMAND"),
            "method": "CONFIRMED_PIVOT_ATR_BANDS_NOT_ORDER_BLOCKS"}


def structure_shift(rows: list[dict[str, Any]], prior_bias: str,
                    left: int = 2, right: int = 2) -> dict[str, Any]:
    """Classify close beyond last confirmed pivot as BOS or counter-bias CHOCH."""
    if prior_bias not in {"BULLISH", "BEARISH", "RANGE", "UNKNOWN"}:
        raise ValueError("invalid prior bias")
    rows = validate_ohlc_rows(rows, min_rows=left+right+5)
    highs = _pivots([float(r["high"]) for r in rows[:-1]], left, right, True)
    lows = _pivots([float(r["low"]) for r in rows[:-1]], left, right, False)
    close=float(rows[-1]["close"])
    up=bool(highs and close>float(highs[-1]["value"]))
    down=bool(lows and close<float(lows[-1]["value"]))
    if up and down: state="AMBIGUOUS"
    elif up: state="BULLISH_BOS" if prior_bias in {"BULLISH", "RANGE", "UNKNOWN"} else "BULLISH_CHOCH"
    elif down: state="BEARISH_BOS" if prior_bias in {"BEARISH", "RANGE", "UNKNOWN"} else "BEARISH_CHOCH"
    else: state="NONE"
    return {"state":state, "reference_high":float(highs[-1]["value"]) if highs else None,
            "reference_low":float(lows[-1]["value"]) if lows else None}


def volatility_regime(rows: list[dict[str, Any]], period: int = 14, history: int = 60) -> dict[str, Any]:
    rows=validate_ohlc_rows(rows, min_rows=period+history+1)
    values=[]
    for end in range(len(rows)-history, len(rows)+1):
        sample=rows[:end]
        values.append(atr_value(sample, period)/float(sample[-1]["close"]))
    baseline=statistics.median(values[:-1])
    current=values[-1]
    ratio=current/baseline if baseline>0 else math.inf
    regime="HIGH" if ratio>=1.8 else "LOW" if ratio<=0.65 else "NORMAL"
    return {"state":regime, "atr_fraction":current, "baseline_fraction":baseline,
            "relative_to_baseline":ratio if math.isfinite(ratio) else None}


def entry_extension_filter(entry: float, reference_ema: float, atr: float,
                           max_extension_atr: float = 1.0) -> dict[str, Any]:
    if not all(_finite(x) for x in (entry, reference_ema, atr, max_extension_atr)) or atr<=0 or max_extension_atr<=0:
        raise ValueError("invalid extension inputs")
    extension=abs(float(entry)-float(reference_ema))/float(atr)
    return {"allowed": extension<=max_extension_atr, "extension_atr":extension,
            "reason": "WITHIN_LIMIT" if extension<=max_extension_atr else "ENTRY_TOO_EXTENDED"}


def net_reward_risk(*, entry: float, stop: float, target: float, side: str,
                    pip_size: float, spread_pips: float = 0.0,
                    commission_pips_round_turn: float = 0.0,
                    slippage_pips_round_turn: float = 0.0) -> dict[str, Any]:
    vals=(entry,stop,target,pip_size,spread_pips,commission_pips_round_turn,slippage_pips_round_turn)
    if not all(_finite(x) for x in vals) or pip_size<=0 or min(spread_pips,commission_pips_round_turn,slippage_pips_round_turn)<0:
        raise ValueError("invalid risk/reward inputs")
    if side not in {"BUY", "SELL"}:
        raise ValueError("invalid side")
    risk=(entry-stop)/pip_size if side=="BUY" else (stop-entry)/pip_size
    reward=(target-entry)/pip_size if side=="BUY" else (entry-target)/pip_size
    if risk<=0 or reward<=0:
        raise ValueError("stop/target are on wrong side")
    costs=spread_pips+commission_pips_round_turn+slippage_pips_round_turn
    net_reward=reward-costs
    net_risk=risk+costs
    rr=net_reward/net_risk
    return {"gross_risk_pips":risk, "gross_reward_pips":reward, "round_turn_cost_pips":costs,
            "net_reward_risk":rr, "net_reward_pips":net_reward,
            "passes_minimum":net_reward>0 and rr>=1.5}


def position_size(*, equity: float, risk_fraction: float, stop_pips: float,
                   pip_value_per_standard_lot: float, lot_step: float = 0.01,
                   min_lot: float = 0.01, max_lot: float = 100.0) -> dict[str, Any]:
    vals=(equity,risk_fraction,stop_pips,pip_value_per_standard_lot,lot_step,min_lot,max_lot)
    if not all(_finite(x) for x in vals) or equity<=0 or not 0<risk_fraction<=0.01 or stop_pips<=0 or pip_value_per_standard_lot<=0 or lot_step<=0 or min_lot<=0 or max_lot<min_lot:
        raise ValueError("invalid sizing inputs; risk_fraction must be >0 and <=1%")
    risk_cash=float(equity)*float(risk_fraction)
    raw=risk_cash/(float(stop_pips)*float(pip_value_per_standard_lot))
    lots=math.floor((raw+1e-12)/lot_step)*lot_step
    if lots<min_lot:
        return {"allowed":False,"lots":0.0,"risk_cash":risk_cash,"reason":"BELOW_MINIMUM_LOT"}
    if lots>max_lot:
        lots=math.floor(max_lot/lot_step)*lot_step
    actual=lots*stop_pips*pip_value_per_standard_lot
    return {"allowed":True,"lots":round(lots,8),"risk_cash":round(risk_cash,2),
            "estimated_cash_risk":round(actual,2),"risk_fraction_actual":actual/equity,
            "note":"Estimate only; pip value depends on account currency and conversion rate."}


def purged_walk_forward_folds(n_rows: int, *, warmup_fraction: float = 0.40,
                              test_fraction: float = 0.10, embargo_rows: int = 1,
                              max_folds: int = 6) -> list[dict[str, int]]:
    """Sequential OOS folds with explicit train/test boundaries and embargo rows."""
    if n_rows<20 or not 0.2<=warmup_fraction<0.8 or not 0<test_fraction<=0.25 or embargo_rows<0 or max_folds<1:
        raise ValueError("invalid walk-forward configuration")
    first=int(n_rows*warmup_fraction)
    width=max(1,int(n_rows*test_fraction))
    folds=[]
    for k in range(max_folds):
        test_start=first+k*width
        test_end=min(n_rows,test_start+width)
        if test_start>=n_rows or test_end<=test_start:
            break
        train_end=max(0,test_start-embargo_rows)
        if train_end<10:
            continue
        folds.append({"fold":k+1,"train_start":0,"train_end":train_end,
                      "embargo_start":train_end,"embargo_end":test_start,
                      "test_start":test_start,"test_end":test_end})
    return folds


def evaluate_oos_gate(fold_metrics: list[dict[str, Any]], *, min_trades: int = 100,
                      min_positive_folds: int = 4, min_profit_factor: float = 1.10,
                      max_drawdown_r: float = 10.0) -> dict[str, Any]:
    """Conservative research gate. It cannot certify future profitability."""
    if not isinstance(fold_metrics,list) or not fold_metrics:
        return {"status":"NOT_EVALUABLE","approved_for_live":False,"reasons":["NO_OOS_FOLDS"]}
    if min_trades<1 or min_positive_folds<1 or min_profit_factor<=0 or max_drawdown_r<=0:
        raise ValueError("invalid gate thresholds")
    reasons=[]; total=0; positive=0; weighted_net=0.0; max_dd=0.0
    for f in fold_metrics:
        try:
            n=int(f["trades"]); net=float(f["net_r"]); pf=float(f["profit_factor"]); dd=float(f["max_drawdown_r"])
        except (KeyError,TypeError,ValueError):
            return {"status":"NOT_EVALUABLE","approved_for_live":False,"reasons":["MALFORMED_FOLD_METRICS"]}
        if n<0 or not all(_finite(x) for x in (net,pf,dd)) or pf<0 or dd<0:
            return {"status":"NOT_EVALUABLE","approved_for_live":False,"reasons":["INVALID_FOLD_METRICS"]}
        total+=n; weighted_net+=net; positive+=net>0; max_dd=max(max_dd,dd)
    if total<min_trades: reasons.append("INSUFFICIENT_OOS_TRADES")
    if positive<min_positive_folds: reasons.append("TOO_FEW_POSITIVE_FOLDS")
    if any(float(f["profit_factor"])<min_profit_factor for f in fold_metrics): reasons.append("PROFIT_FACTOR_BELOW_FLOOR_IN_ONE_OR_MORE_FOLDS")
    if max_dd>max_drawdown_r: reasons.append("MAX_DRAWDOWN_EXCEEDED")
    # This gate is intentionally incapable of enabling live trading.
    return {"status":"RESEARCH_PASS" if not reasons else "RESEARCH_FAIL",
            "approved_for_live":False,"total_trades":total,"positive_folds":positive,
            "aggregate_net_r":round(weighted_net,3),"max_fold_drawdown_r":round(max_dd,3),
            "reasons":reasons,"warning":"Research gate only; not a guarantee or live-trading authorization."}
