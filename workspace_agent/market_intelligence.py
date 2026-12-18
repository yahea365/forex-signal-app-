"""Multi-timeframe market-intelligence diagnostics for Workspace research.

This module is deliberately read-only and descriptive: it computes reproducible
features from validated closed OHLC bars, never creates orders or claims a
calibrated probability. Missing external feeds remain explicitly unavailable.
"""
from __future__ import annotations

from math import sqrt
from statistics import mean, pstdev
from typing import Any


TIMEFRAMES = ("M5", "M15", "H1", "H4", "D1")
TIMEFRAME_MS = {"M5": 300_000, "M15": 900_000, "H1": 3_600_000, "H4": 14_400_000, "D1": 86_400_000}


def _finite(values: list[float]) -> bool:
    return all(v == v and abs(v) != float("inf") for v in values)


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    alpha = 2.0 / (period + 1)
    result = mean(values[:period])
    for value in values[period:]:
        result = alpha * value + (1 - alpha) * result
    return result


def _rsi(values: list[float], period: int = 14) -> float | None:
    """Wilder RSI using recursive average gain/loss, not a simple rolling mean."""
    if len(values) <= period:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    avg_gain = mean(max(0.0, x) for x in changes[:period])
    avg_loss = mean(max(0.0, -x) for x in changes[:period])
    for change in changes[period:]:
        avg_gain = (avg_gain * (period - 1) + max(0.0, change)) / period
        avg_loss = (avg_loss * (period - 1) + max(0.0, -change)) / period
    if avg_loss == 0:
        return 100.0 if avg_gain else 50.0
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def _true_ranges(rows: list[dict]) -> list[float]:
    values = []
    for i in range(1, len(rows)):
        row, prev = rows[i], rows[i - 1]
        values.append(max(row["high"] - row["low"],
                          abs(row["high"] - prev["close"]),
                          abs(row["low"] - prev["close"])))
    return values


def _atr(rows: list[dict], period: int = 14) -> float | None:
    tr = _true_ranges(rows)
    if len(tr) < period:
        return None
    value = mean(tr[:period])
    for current in tr[period:]:
        value = (value * (period - 1) + current) / period
    return value


def _adx(rows: list[dict], period: int = 14) -> float | None:
    """Canonical Wilder-smoothed ADX; requires enough bars for DX and ADX seeds."""
    if len(rows) < (2 * period + 1):
        return None
    plus_dm, minus_dm, tr = [], [], []
    for i in range(1, len(rows)):
        cur, prev = rows[i], rows[i - 1]
        up = cur["high"] - prev["high"]
        down = prev["low"] - cur["low"]
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        tr.append(max(cur["high"] - cur["low"],
                      abs(cur["high"] - prev["close"]),
                      abs(cur["low"] - prev["close"])))
    smooth_tr = sum(tr[:period])
    smooth_plus = sum(plus_dm[:period])
    smooth_minus = sum(minus_dm[:period])
    dx_values = []
    for i in range(period - 1, len(tr)):
        if i >= period:
            smooth_tr = smooth_tr - smooth_tr / period + tr[i]
            smooth_plus = smooth_plus - smooth_plus / period + plus_dm[i]
            smooth_minus = smooth_minus - smooth_minus / period + minus_dm[i]
        if smooth_tr <= 0:
            dx_values.append(0.0)
            continue
        pdi = 100.0 * smooth_plus / smooth_tr
        mdi = 100.0 * smooth_minus / smooth_tr
        dx_values.append(100.0 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0)
    if len(dx_values) < period:
        return None
    adx = mean(dx_values[:period])
    for dx in dx_values[period:]:
        adx = (adx * (period - 1) + dx) / period
    return adx


def _correlation(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 20:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = mean(a), mean(b)
    da, db = [x - ma for x in a], [x - mb for x in b]
    denom = sqrt(sum(x*x for x in da) * sum(x*x for x in db))
    return sum(x*y for x, y in zip(da, db)) / denom if denom else None


def _frame_features(rows: list[dict]) -> dict:
    if len(rows) < 30:
        return {"status": "INSUFFICIENT_HISTORY", "bars": len(rows)}
    closes = [float(x["close"]) for x in rows]
    highs = [float(x["high"]) for x in rows]
    lows = [float(x["low"]) for x in rows]
    last = rows[-1]
    atr = _atr(rows)
    ema20, ema50, ema200 = (_ema(closes, p) for p in (20, 50, 200))
    returns = [closes[i] / closes[i-1] - 1 for i in range(1, len(closes)) if closes[i-1]]
    recent = closes[-20:]
    # Kaufman-style efficiency ratio: directional displacement divided by total path.
    path_length = sum(abs(closes[i] - closes[i-1]) for i in range(len(closes)-20, len(closes)))
    efficiency_ratio_20 = abs(closes[-1] - closes[-21]) / path_length if path_length else 0.0
    vol_5 = pstdev(returns[-5:]) if len(returns) >= 5 else None
    vol_20 = pstdev(returns[-20:]) if len(returns) >= 20 else None
    realized_vol_ratio_5_20 = vol_5 / vol_20 if vol_5 is not None and vol_20 else None
    sd = pstdev(recent) if len(recent) >= 2 else 0.0
    mean20 = mean(recent)
    bb_z = (closes[-1] - mean20) / sd if sd else None
    prior_high, prior_low = max(highs[-21:-1]), min(lows[-21:-1])
    candle_range = max(0.0, float(last["high"]) - float(last["low"]))
    body = abs(float(last["close"]) - float(last["open"]))
    upper_wick = float(last["high"]) - max(float(last["open"]), float(last["close"]))
    lower_wick = min(float(last["open"]), float(last["close"])) - float(last["low"])
    # A pivot is confirmed only after two right-hand bars; no retrospective repaint.
    pivot_high = (rows[-3]["high"] if rows[-3]["high"] > rows[-4]["high"]
                  and rows[-3]["high"] > rows[-2]["high"] else None)
    pivot_low = (rows[-3]["low"] if rows[-3]["low"] < rows[-4]["low"]
                 and rows[-3]["low"] < rows[-2]["low"] else None)
    if ema20 is not None and ema50 is not None:
        trend = "UP" if closes[-1] > ema20 > ema50 else "DOWN" if closes[-1] < ema20 < ema50 else "MIXED"
    else:
        trend = "UNKNOWN"
    adx = _adx(rows)
    if adx is None:
        regime = "UNKNOWN"
    elif adx >= 25:
        regime = "TRENDING"
    elif adx <= 18:
        regime = "RANGING"
    else:
        regime = "TRANSITION"
    return {
        "status": "AVAILABLE", "bars": len(rows), "last_bar_ts": int(last["ts"]),
        "last_close": closes[-1], "ema20": ema20, "ema50": ema50, "ema200": ema200,
        "momentum_5": closes[-1] - closes[-6] if len(closes) >= 6 else None,
        "range_position_20": ((closes[-1] - prior_low) / (prior_high - prior_low))
                             if prior_high > prior_low else None,
        "rsi14": _rsi(closes), "atr14": atr,
        "atr_pct": (atr / closes[-1] * 100) if atr is not None and closes[-1] else None,
        "adx14": adx, "regime": regime, "trend_structure": trend,
        "macd_line": (_ema(closes, 12) - _ema(closes, 26))
                     if _ema(closes, 12) is not None and _ema(closes, 26) is not None else None,
        "bollinger_z20": bb_z,
        "donchian_20": {"prior_high": prior_high, "prior_low": prior_low,
                        "breakout": "UP" if closes[-1] > prior_high else
                                    "DOWN" if closes[-1] < prior_low else "NONE"},
        "candle_anatomy": {
            "range": candle_range, "body": body, "upper_wick": upper_wick,
            "lower_wick": lower_wick,
            "body_to_range": body / candle_range if candle_range else None,
        },
        "confirmed_pivot_high_2bar_delay": pivot_high,
        "confirmed_pivot_low_2bar_delay": pivot_low,
        "return_volatility_20": vol_20,
        "efficiency_ratio_20": efficiency_ratio_20,
        "realized_vol_ratio_5_20": realized_vol_ratio_5_20,
    }


def _aligned_returns(frames: dict[str, list[dict]], timeframe: str) -> dict[str, dict[int, float]]:
    """Emit returns only across adjacent candles with the exact timeframe interval."""
    interval = TIMEFRAME_MS[timeframe]
    out = {}
    for symbol, rows in frames.items():
        by_ts = {}
        previous = None
        for row in rows:
            ts, close = int(row["ts"]), float(row["close"])
            if previous and previous[1] > 0 and ts - previous[0] == interval:
                by_ts[ts] = close / previous[1] - 1
            previous = (ts, close)
        out[symbol] = by_ts
    return out


def build_market_intelligence(bars_by_symbol: dict[str, dict[str, list[dict]]],
                              context: dict | None = None) -> list[dict]:
    """Build timestamp-aligned diagnostics across all supplied symbols/timeframes."""
    context = context if isinstance(context, dict) else {}
    output = []
    for symbol, frames in bars_by_symbol.items():
        features = {}
        for timeframe in TIMEFRAMES:
            rows = frames.get(timeframe) or []
            if rows:
                features[timeframe] = _frame_features(rows)
        available = [tf for tf, value in features.items() if value.get("status") == "AVAILABLE"]
        trends = [features[tf]["trend_structure"] for tf in ("M15", "H1", "H4", "D1")
                  if tf in features and features[tf].get("trend_structure") in {"UP", "DOWN"}]
        alignment = "UP" if trends and all(x == "UP" for x in trends) else (
            "DOWN" if trends and all(x == "DOWN" for x in trends) else "MIXED_OR_INCOMPLETE")
        output.append({
            "engine_id": "MARKET_INTELLIGENCE_PRICE_ACTION",
            "symbol": symbol, "horizon": "ALL", "status": "AVAILABLE" if available else "NO_VERIFIED_DATA",
            "evidence_state": "RESEARCH_ONLY", "decision": "OBSERVE_ONLY",
            "facts": {"timeframes": features, "multi_timeframe_alignment": alignment,
                      "available_timeframes": available,
                      "method": "OHLC_PRICE_ACTION_INDICATOR_REGIME_V1",
                      "probabilities_calibrated": False},
        })

    for timeframe in TIMEFRAMES:
        frames = {symbol: values.get(timeframe, []) for symbol, values in bars_by_symbol.items()
                  if values.get(timeframe)}
        aligned = _aligned_returns(frames, timeframe)
        symbols = sorted(aligned)
        matrix = {}
        for i, left in enumerate(symbols):
            matrix[left] = {}
            for right in symbols:
                common = sorted(set(aligned[left]) & set(aligned[right]))
                matrix[left][right] = _correlation(
                    [aligned[left][ts] for ts in common],
                    [aligned[right][ts] for ts in common]) if left != right else 1.0
        if frames:
            output.append({
                "engine_id": "MARKET_INTELLIGENCE_CROSS_ASSET",
                "symbol": "FX_UNIVERSE", "horizon": timeframe,
                "status": "AVAILABLE", "evidence_state": "RESEARCH_ONLY",
                "decision": "OBSERVE_ONLY",
                "facts": {"timeframe": timeframe, "symbols": symbols,
                          "aligned_return_correlation": matrix,
                          "sample_method": "EXACT_COMMON_CANDLE_CLOSE_TIMESTAMPS_AND_ADJACENT_BARS",
                          "missing_bar_policy": "DROP_RETURN_AFTER_GAP",
                          "minimum_pair_observations": 20,
                          "probabilities_calibrated": False},
            })

    dxy = context.get("dxy") if isinstance(context.get("dxy"), dict) else {}
    news = context.get("news") if isinstance(context.get("news"), dict) else {}
    macro = context.get("economic_indicators") if isinstance(context.get("economic_indicators"), dict) else {}
    output.append({
        "engine_id": "MARKET_INTELLIGENCE_CONTEXT_COVERAGE", "symbol": "FX_UNIVERSE",
        "horizon": "ALL", "status": "AVAILABLE",
        "evidence_state": "RESEARCH_ONLY", "decision": "OBSERVE_ONLY",
        "facts": {
            "dxy_status": "AVAILABLE" if dxy.get("valid") else "UNKNOWN_OR_UNAVAILABLE",
            "high_impact_news_count": len(news.get("events", [])) if isinstance(news.get("events"), list) else 0,
            "high_impact_macro_count": len(macro.get("events", [])) if isinstance(macro.get("events"), list) else 0,
            "external_feeds_not_connected": [
                "LIVE_BID_ASK_TICKS", "ECONOMIC_CALENDAR_HISTORY", "CENTRAL_BANK_RATE_SERIES",
                "SOVEREIGN_YIELDS", "OPTIONS_IMPLIED_VOLATILITY", "POSITIONING_SENTIMENT",
                "BROKER_EXECUTION_SLIPPAGE", "ORDER_FLOW",
            ],
            "policy": "MISSING_CONTEXT_IS_UNKNOWN_NOT_ZERO; NO_SYNTHETIC_DATA",
            "execution_enabled": False,
        },
    })
    return output
