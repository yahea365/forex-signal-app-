"""Market-structure, support/resistance and MACD diagnostics. No order execution."""
from __future__ import annotations
from typing import Any
import math


def _ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    value = sum(values[:period]) / period
    out[period - 1] = value
    alpha = 2.0 / (period + 1)
    for i in range(period, len(values)):
        value = alpha * values[i] + (1 - alpha) * value
        out[i] = value
    return out


def macd_state(rows: list[dict[str, Any]]) -> dict[str, Any]:
    closes = [float(r['close']) for r in rows]
    fast, slow = _ema(closes, 12), _ema(closes, 26)
    line = [None if a is None or b is None else a - b for a, b in zip(fast, slow)]
    valid = [x for x in line if x is not None]
    if len(valid) < 9:
        return {'state': 'UNKNOWN', 'macd': None, 'signal': None, 'histogram': None}
    signal_values = _ema(valid, 9)
    m, s = valid[-1], signal_values[-1]
    if s is None:
        return {'state': 'UNKNOWN', 'macd': m, 'signal': None, 'histogram': None}
    hist = m - s
    state = 'BUY' if hist > 1e-10 else 'SELL' if hist < -1e-10 else 'NEUTRAL'
    return {'state': state, 'macd': round(m, 8), 'signal': round(s, 8), 'histogram': round(hist, 8)}


def _pivots(rows: list[dict[str, Any]], left: int = 3, right: int = 3) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    highs, lows = [], []
    for i in range(left, len(rows) - right):
        h = float(rows[i]['high'])
        l = float(rows[i]['low'])
        if all(h > float(rows[j]['high']) for j in range(i-left, i)) and all(h >= float(rows[j]['high']) for j in range(i+1, i+right+1)):
            highs.append((i, h))
        if all(l < float(rows[j]['low']) for j in range(i-left, i)) and all(l <= float(rows[j]['low']) for j in range(i+1, i+right+1)):
            lows.append((i, l))
    return highs, lows


def _atr14(rows: list[dict[str, Any]]) -> float:
    if len(rows) < 15:
        return 0.0
    true_ranges = []
    for i in range(1, len(rows)):
        cur, prev = rows[i], rows[i - 1]
        true_ranges.append(max(
            float(cur['high']) - float(cur['low']),
            abs(float(cur['high']) - float(prev['close'])),
            abs(float(cur['low']) - float(prev['close'])),
        ))
    return sum(true_ranges[-14:]) / min(14, len(true_ranges[-14:]))


def _cluster_zones(pivots: list[tuple[int, float]], atr: float, side: str,
                   close: float) -> list[dict[str, Any]]:
    """Cluster confirmed pivot prices into ATR-scaled zones, not single-tick lines."""
    if not pivots or atr <= 0:
        return []
    tolerance = max(atr * 0.25, 1e-8)
    groups: list[list[tuple[int, float]]] = []
    for item in sorted(pivots, key=lambda x: x[1]):
        if groups and abs(item[1] - sum(x[1] for x in groups[-1]) / len(groups[-1])) <= tolerance:
            groups[-1].append(item)
        else:
            groups.append([item])
    zones = []
    for group in groups:
        prices = [price for _, price in group]
        center = sum(prices) / len(prices)
        # A support must be at/below price; resistance must be at/above it.
        if side == 'support' and center > close + tolerance:
            continue
        if side == 'resistance' and center < close - tolerance:
            continue
        zones.append({
            'lower': round(min(prices) - tolerance * 0.15, 5),
            'upper': round(max(prices) + tolerance * 0.15, 5),
            'mid': round(center, 5),
            'touches': len(group),
            'last_touch_bars_ago': max(0, max(i for i, _ in group)),
            'strength': 'STRONG' if len(group) >= 3 else 'MODERATE' if len(group) == 2 else 'WEAK',
        })
    # Most relevant/nearest zone first. The exact bar age is converted by caller below.
    zones.sort(key=lambda z: abs(z['mid'] - close))
    return zones[:3]


def market_structure(rows: list[dict[str, Any]], lookback: int = 120) -> dict[str, Any]:
    sample = rows[-lookback:]
    highs, lows = _pivots(sample)
    close = float(sample[-1]['close'])
    atr = _atr14(sample)
    supports = [p for _, p in lows if p <= close]
    resistances = [p for _, p in highs if p >= close]
    support = max(supports) if supports else None
    resistance = min(resistances) if resistances else None
    structure = 'UNKNOWN'
    if len(highs) >= 2 and len(lows) >= 2:
        hh = highs[-1][1] > highs[-2][1]
        hl = lows[-1][1] > lows[-2][1]
        lh = highs[-1][1] < highs[-2][1]
        ll = lows[-1][1] < lows[-2][1]
        if hh and hl: structure = 'BULLISH'
        elif lh and ll: structure = 'BEARISH'
        else: structure = 'RANGE'
    support_zones = _cluster_zones(lows, atr, 'support', close)
    resistance_zones = _cluster_zones(highs, atr, 'resistance', close)
    for zone in support_zones + resistance_zones:
        zone['distance_atr'] = round(abs(zone['mid'] - close) / atr, 3) if atr else None
        # Convert pivot index to recency (the pivot is confirmed only after right bars).
        zone['last_touch_bars_ago'] = max(0, len(sample) - 1 - zone['last_touch_bars_ago'])
    return {
        'state': structure,
        'support': None if support is None else round(support, 5),
        'resistance': None if resistance is None else round(resistance, 5),
        'support_zones': support_zones,
        'resistance_zones': resistance_zones,
        'atr': round(atr, 6) if atr else None,
        'pivot_highs': [round(p, 5) for _, p in highs[-3:]],
        'pivot_lows': [round(p, 5) for _, p in lows[-3:]],
    }


def false_breakout(rows: list[dict[str, Any]], window: int = 20) -> dict[str, Any]:
    if len(rows) < window + 1:
        return {'detected': False, 'direction': None}
    prior = rows[-window-1:-1]
    last = rows[-1]
    prior_high = max(float(r['high']) for r in prior)
    prior_low = min(float(r['low']) for r in prior)
    high, low, close = float(last['high']), float(last['low']), float(last['close'])
    if high > prior_high and close < prior_high:
        return {'detected': True, 'direction': 'UP'}
    if low < prior_low and close > prior_low:
        return {'detected': True, 'direction': 'DOWN'}
    return {'detected': False, 'direction': None}
