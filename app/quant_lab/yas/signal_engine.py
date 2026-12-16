"""YAS dual-mode signal engine for EURUSD and GBPUSD.

Research-only implementation. Inputs must contain completed, chronologically
ordered OHLC bars. pandas and numpy are the only required dependencies.
No broker execution or writes to ELIA QUANT signal state are performed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import numpy as np
import pandas as pd


class Direction(Enum):
    NONE = 0
    BUY = 1
    SELL = -1


class Mode(Enum):
    SCALP = "scalp"
    SWING = "swing"


@dataclass
class Signal:
    direction: Direction = Direction.NONE
    entry: float = 0.0
    sl: float = 0.0
    tp: float = 0.0
    sl_pips: float = 0.0
    tp_pips: float = 0.0
    score: int = 0
    mode: Mode = Mode.SCALP
    tag: str = ""
    time: Optional[datetime] = None
    state: str = "WAIT"
    reason: str = "NO_SETUP"

    @property
    def is_valid(self) -> bool:
        return self.direction is not Direction.NONE

    @property
    def reward_risk(self) -> Optional[float]:
        return self.tp_pips / self.sl_pips if self.sl_pips > 0 else None

    def to_dict(self) -> dict:
        return {
            "direction": self.direction.name,
            "entry": round(float(self.entry), 6),
            "sl": round(float(self.sl), 6),
            "tp": round(float(self.tp), 6),
            "sl_pips": round(float(self.sl_pips), 2),
            "tp_pips": round(float(self.tp_pips), 2),
            "reward_risk": round(self.reward_risk, 3) if self.reward_risk is not None else None,
            "score": int(self.score),
            "score_is_probability": False,
            "mode": self.mode.value,
            "tag": self.tag,
            "time": self.time.isoformat() if self.time else None,
            "state": self.state,
            "reason": self.reason,
            "execution_enabled": False,
        }


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.astype(float).ewm(span=length, adjust=False, min_periods=length).mean()


def rsi(close: pd.Series, length: int = 14) -> pd.Series:
    delta = close.astype(float).diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    avg_loss = loss.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    result = 100.0 - 100.0 / (1.0 + rs)
    result = result.where(avg_loss.ne(0.0), 100.0)
    result = result.where(avg_gain.ne(0.0) | avg_loss.ne(0.0), 50.0)
    return result.fillna(50.0)


def adx(high: pd.Series, low: pd.Series, close: pd.Series,
        length: int = 14) -> pd.Series:
    high, low, close = high.astype(float), low.astype(float), close.astype(float)
    previous_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - previous_close).abs(),
        (low - previous_close).abs(),
    ], axis=1).max(axis=1)
    up, down = high.diff(), -low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=high.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=high.index)
    atr = tr.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()
    plus = 100.0 * plus_dm.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean() / atr.replace(0, np.nan)
    minus = 100.0 * minus_dm.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean() / atr.replace(0, np.nan)
    denominator = (plus + minus).replace(0, np.nan)
    dx = 100.0 * (plus - minus).abs() / denominator
    return dx.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean().fillna(0.0)


def _validated_frame(frame: pd.DataFrame, minimum: int) -> tuple[bool, str]:
    if not isinstance(frame, pd.DataFrame):
        return False, "DATAFRAME_REQUIRED"
    required = {"open", "high", "low", "close"}
    if not required.issubset(frame.columns):
        return False, "OHLC_COLUMNS_MISSING"
    if len(frame) < minimum:
        return False, "INSUFFICIENT_CLOSED_BARS"
    values = frame[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values <= 0).any():
        return False, "INVALID_OHLC_VALUES"
    op, hi, lo, cl = values.T
    if ((lo > np.minimum(op, cl)) | (hi < np.maximum(op, cl)) | (lo > hi)).any():
        return False, "INCONSISTENT_OHLC"
    if not frame.index.is_monotonic_increasing or frame.index.has_duplicates:
        return False, "BARS_NOT_STRICTLY_CHRONOLOGICAL"
    return True, "OK"


def _fractals(high: pd.Series, low: pd.Series, window: int = 5):
    if window < 3 or window % 2 == 0:
        raise ValueError("FRACTAL_WINDOW_MUST_BE_ODD_AND_AT_LEAST_3")
    half = window // 2
    highs, lows = [], []
    hv, lv = high.to_numpy(float), low.to_numpy(float)
    for i in range(half, len(high) - half):
        h_slice, l_slice = hv[i-half:i+half+1], lv[i-half:i+half+1]
        # Strict unique extrema avoid ambiguous tied pivots.
        if hv[i] == h_slice.max() and np.count_nonzero(h_slice == hv[i]) == 1:
            highs.append((i, float(hv[i])))
        if lv[i] == l_slice.min() and np.count_nonzero(l_slice == lv[i]) == 1:
            lows.append((i, float(lv[i])))
    # A pivot is only known after the right-side confirmation bars have closed.
    confirmed_before = len(high) - half
    return ([p for p in highs if p[0] < confirmed_before],
            [p for p in lows if p[0] < confirmed_before])


def fractals(high: pd.Series, low: pd.Series, window: int = 5) -> tuple[pd.Series, pd.Series]:
    """Return confirmed, unique fractal pivots as aligned pandas Series."""
    highs, lows = _fractals(high, low, window)
    high_points = pd.Series(np.nan, index=high.index, dtype=float)
    low_points = pd.Series(np.nan, index=low.index, dtype=float)
    for index, value in highs:
        high_points.iloc[index] = value
    for index, value in lows:
        low_points.iloc[index] = value
    return high_points, low_points


def _frame_fingerprint(frame: pd.DataFrame) -> tuple[str, str]:
    """Stable timestamp plus collision-resistant digest of the complete frame."""
    raw = pd.util.hash_pandas_object(frame, index=True).to_numpy().tobytes()
    return str(frame.index[-1]), hashlib.sha256(raw).hexdigest()


def _latest_bullish_impulse(pivot_lows, pivot_highs):
    """Newest confirmed high paired with the nearest preceding confirmed low."""
    if not pivot_highs:
        return None
    high_point = pivot_highs[-1]
    preceding_lows = [point for point in pivot_lows if point[0] < high_point[0]]
    if not preceding_lows:
        return None
    return max(preceding_lows, key=lambda point: point[0]), high_point


def _latest_bearish_impulse(pivot_highs, pivot_lows):
    """Newest confirmed low paired with the nearest preceding confirmed high."""
    if not pivot_lows:
        return None
    low_point = pivot_lows[-1]
    preceding_highs = [point for point in pivot_highs if point[0] < low_point[0]]
    if not preceding_highs:
        return None
    return max(preceding_highs, key=lambda point: point[0]), low_point


def _reversal_reclaim_confirmed(frame: pd.DataFrame, direction: Direction) -> bool:
    """Require a completed directional candle to reclaim the prior bar extreme."""
    if len(frame) < 2:
        return False
    previous = frame.iloc[-2]
    current = frame.iloc[-1]
    if direction is Direction.BUY:
        return bool(current["close"] > current["open"] and
                    current["close"] > previous["high"])
    if direction is Direction.SELL:
        return bool(current["close"] < current["open"] and
                    current["close"] < previous["low"])
    return False


def last_swings(high: pd.Series, low: pd.Series,
                window: int = 5) -> tuple[Optional[float], Optional[float]]:
    """Return latest confirmed swing high and low; no unconfirmed right-edge pivot."""
    highs, lows = _fractals(high, low, window)
    return (highs[-1][1] if highs else None,
            lows[-1][1] if lows else None)


def pip_size(symbol: str) -> float:
    return 0.01 if "JPY" in symbol.upper() else 0.0001


class SignalEngine:
    def __init__(self, symbol: str, pip: Optional[float] = None):
        self.symbol = symbol.upper()
        if self.symbol not in {"EURUSD", "GBPUSD"}:
            raise ValueError("YAS_SUPPORTS_EURUSD_AND_GBPUSD_ONLY")
        self.pip = float(pip if pip is not None else pip_size(self.symbol))
        if not np.isfinite(self.pip) or self.pip <= 0:
            raise ValueError("PIP_SIZE_MUST_BE_POSITIVE")

        self.ema_fast = 5
        self.ema_slow = 20
        self.rsi_len = 14
        self.rsi_bull = 55.0
        self.rsi_bear = 45.0
        self.adx_len = 14
        self.adx_min = 20.0
        self.h1_ema_len = 50
        self.scalp_sl_pip = 50.0
        self.scalp_tp_pip = 30.0
        self.crossover_only = False

        self.h4_ema_len = 50
        self.fractal_window = 5
        self.fib_level = 0.618
        self.fib_tol_pip = 10.0
        self.swing_sl_buf_pip = 20.0
        self.swing_rr = 2.0
        self._last_emission: dict[str, tuple[str, str, Signal]] = {}

    def _empty(self, mode: Mode, reason: str, time_value=None) -> Signal:
        return Signal(mode=mode, time=time_value or datetime.now(timezone.utc), reason=reason)

    def scalp_signal(self, m5: pd.DataFrame, h1: pd.DataFrame) -> Signal:
        ok, reason = _validated_frame(m5, max(self.ema_slow, self.rsi_len, self.adx_len) + 5)
        if not ok:
            return self._empty(Mode.SCALP, "M5_" + reason)
        ok, reason = _validated_frame(h1, self.h1_ema_len + 2)
        if not ok:
            return self._empty(Mode.SCALP, "H1_" + reason)

        ef, es = ema(m5.close, self.ema_fast), ema(m5.close, self.ema_slow)
        rv = rsi(m5.close, self.rsi_len)
        av = adx(m5.high, m5.low, m5.close, self.adx_len)
        h1e = ema(h1.close, self.h1_ema_len)
        if not all(np.isfinite(x) for x in (ef.iloc[-1], es.iloc[-1], rv.iloc[-1], av.iloc[-1], h1e.iloc[-1])):
            return self._empty(Mode.SCALP, "INDICATOR_WARMUP")
        up_state, down_state = ef.iloc[-1] > es.iloc[-1], ef.iloc[-1] < es.iloc[-1]
        if self.crossover_only:
            up = up_state and ef.iloc[-2] <= es.iloc[-2]
            down = down_state and ef.iloc[-2] >= es.iloc[-2]
        else:
            up, down = up_state, down_state
        if not (up or down):
            return self._empty(Mode.SCALP, "EMA_NEUTRAL")
        if not ((up and rv.iloc[-1] > self.rsi_bull) or (down and rv.iloc[-1] < self.rsi_bear)):
            return self._empty(Mode.SCALP, "RSI_CONFIRMATION_MISSING")
        if av.iloc[-1] < self.adx_min:
            return self._empty(Mode.SCALP, "ADX_BELOW_THRESHOLD")
        h1_close = float(h1.close.iloc[-1])
        if not ((up and h1_close > h1e.iloc[-1]) or (down and h1_close < h1e.iloc[-1])):
            return self._empty(Mode.SCALP, "H1_TREND_MISALIGNED")

        price = float(m5.close.iloc[-1])
        direction = Direction.BUY if up else Direction.SELL
        sl_d, tp_d = self.scalp_sl_pip * self.pip, self.scalp_tp_pip * self.pip
        entry, sl, tp = (price, price - sl_d, price + tp_d) if up else (price, price + sl_d, price - tp_d)
        bar_key, data_key = _frame_fingerprint(m5)
        fingerprint = (direction.name, f"{bar_key}:{data_key}")
        previous = self._last_emission.get("scalp")
        if previous and previous[:2] == fingerprint:
            return replace(previous[2])
        signal = Signal(direction, entry, sl, tp, self.scalp_sl_pip, self.scalp_tp_pip,
                        4, Mode.SCALP, f"SCALP_{direction.name}", m5.index[-1].to_pydatetime() if hasattr(m5.index[-1], "to_pydatetime") else datetime.now(timezone.utc),
                        "RESEARCH_SIGNAL", "EMA_RSI_ADX_H1_CONFLUENCE")
        self._last_emission["scalp"] = (*fingerprint, signal)
        return signal

    def swing_signal(self, h4: pd.DataFrame) -> Signal:
        ok, reason = _validated_frame(h4, max(self.h4_ema_len, self.fractal_window * 3) + 2)
        if not ok:
            return self._empty(Mode.SWING, reason)
        trend = ema(h4.close, self.h4_ema_len).iloc[-1]
        if not np.isfinite(trend):
            return self._empty(Mode.SWING, "EMA_WARMUP")
        close = float(h4.close.iloc[-1])
        bull, bear = close > trend, close < trend
        if not (bull or bear):
            return self._empty(Mode.SWING, "H4_TREND_NEUTRAL")

        pivot_highs, pivot_lows = _fractals(h4.high, h4.low, self.fractal_window)
        if len(pivot_highs) < 1 or len(pivot_lows) < 1:
            return self._empty(Mode.SWING, "CONFIRMED_SWINGS_UNAVAILABLE")
        tol = self.fib_tol_pip * self.pip

        if bull:
            # Bullish impulse must be a confirmed low followed by a confirmed high.
            impulse = _latest_bullish_impulse(pivot_lows, pivot_highs)
            if impulse is None:
                return self._empty(Mode.SWING, "NO_CONFIRMED_BULLISH_LEG")
            low_p, high_p = impulse
            if high_p[1] <= low_p[1]:
                return self._empty(Mode.SWING, "INVALID_BULLISH_LEG")
            fib_entry = high_p[1] - (high_p[1] - low_p[1]) * self.fib_level
            if abs(close - fib_entry) > tol:
                return self._empty(Mode.SWING, "PRICE_OUTSIDE_FIB_RETRACE")
            if not _reversal_reclaim_confirmed(h4, Direction.BUY):
                return self._empty(Mode.SWING, "BULLISH_RECLAIM_NOT_CONFIRMED")
            entry, sl = close, low_p[1] - self.swing_sl_buf_pip * self.pip
            if sl >= entry:
                return self._empty(Mode.SWING, "INVALID_BUY_STOP")
            tp = entry + (entry - sl) * self.swing_rr
            direction = Direction.BUY
        else:
            impulse = _latest_bearish_impulse(pivot_highs, pivot_lows)
            if impulse is None:
                return self._empty(Mode.SWING, "NO_CONFIRMED_BEARISH_LEG")
            high_p, low_p = impulse
            if high_p[1] <= low_p[1]:
                return self._empty(Mode.SWING, "INVALID_BEARISH_LEG")
            fib_entry = low_p[1] + (high_p[1] - low_p[1]) * self.fib_level
            if abs(close - fib_entry) > tol:
                return self._empty(Mode.SWING, "PRICE_OUTSIDE_FIB_RETRACE")
            if not _reversal_reclaim_confirmed(h4, Direction.SELL):
                return self._empty(Mode.SWING, "BEARISH_RECLAIM_NOT_CONFIRMED")
            entry, sl = close, high_p[1] + self.swing_sl_buf_pip * self.pip
            if sl <= entry:
                return self._empty(Mode.SWING, "INVALID_SELL_STOP")
            tp = entry - (sl - entry) * self.swing_rr
            direction = Direction.SELL

        sl_pips, tp_pips = abs(entry - sl) / self.pip, abs(tp - entry) / self.pip
        bar_key, data_key = _frame_fingerprint(h4)
        fingerprint = (direction.name, f"{bar_key}:{data_key}")
        previous = self._last_emission.get("swing")
        if previous and previous[:2] == fingerprint:
            return replace(previous[2])
        signal = Signal(direction, entry, sl, tp, sl_pips, tp_pips, 3, Mode.SWING,
                        f"SWING_{direction.name}_FIB_{self.fib_level}",
                        h4.index[-1].to_pydatetime() if hasattr(h4.index[-1], "to_pydatetime") else datetime.now(timezone.utc),
                        "RESEARCH_SIGNAL", "H4_EMA_CONFIRMED_FRACTAL_FIB")
        self._last_emission["swing"] = (*fingerprint, signal)
        return signal

    def get(self, mode: Mode, **data) -> Signal:
        if mode is Mode.SCALP:
            return self.scalp_signal(data["m5"], data["h1"])
        if mode is Mode.SWING:
            return self.swing_signal(data["h4"])
        raise ValueError(f"Unknown mode: {mode}")

    def reset_state(self) -> None:
        self._last_emission.clear()
