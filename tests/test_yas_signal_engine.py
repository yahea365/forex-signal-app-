import numpy as np
import pandas as pd

from app.quant_lab.yas.signal_engine import (
    Direction, Mode, SignalEngine, adx, rsi, _fractals, fractals, last_swings
)


def bars(values, freq):
    close = pd.Series(values, dtype=float)
    open_ = close.shift(1).fillna(close.iloc[0])
    frame = pd.DataFrame({
        "open": open_,
        "high": np.maximum(open_, close) + 0.0002,
        "low": np.minimum(open_, close) - 0.0002,
        "close": close,
    })
    frame.index = pd.date_range("2026-01-01", periods=len(frame), freq=freq, tz="UTC")
    return frame


def test_rsi_handles_flat_and_one_way_series():
    flat = pd.Series([1.2] * 40)
    rising = pd.Series(np.linspace(1.1, 1.2, 40))
    assert rsi(flat).iloc[-1] == 50.0
    assert rsi(rising).iloc[-1] == 100.0


def test_scalp_emits_one_signal_per_closed_bar():
    m5 = bars(np.linspace(1.10, 1.15, 120), "5min")
    h1 = bars(np.linspace(1.05, 1.14, 100), "1h")
    engine = SignalEngine("EURUSD")
    signal = engine.scalp_signal(m5, h1)
    assert signal.is_valid
    assert signal.direction is Direction.BUY
    assert signal.mode is Mode.SCALP
    assert signal.sl < signal.entry < signal.tp
    duplicate = engine.scalp_signal(m5, h1)
    assert duplicate.is_valid
    assert duplicate.to_dict() == signal.to_dict()


def test_scalp_rejects_incomplete_history_and_bad_ohlc():
    engine = SignalEngine("GBPUSD")
    short = bars(np.linspace(1.1, 1.2, 20), "5min")
    h1 = bars(np.linspace(1.1, 1.2, 80), "1h")
    assert engine.scalp_signal(short, h1).reason.startswith("M5_")
    bad = bars(np.linspace(1.1, 1.2, 80), "5min")
    bad.iloc[-1, bad.columns.get_loc("low")] = 2.0
    assert engine.scalp_signal(bad, h1).reason == "M5_INCONSISTENT_OHLC"


def test_adx_is_finite_and_non_negative():
    frame = bars(np.linspace(1.1, 1.2, 100), "5min")
    result = adx(frame.high, frame.low, frame.close)
    assert np.isfinite(result.to_numpy()).all()
    assert (result >= 0).all()


def test_fractals_only_return_confirmed_unique_pivots():
    high = pd.Series([1, 2, 3, 2, 1, 2, 3, 2, 1], dtype=float)
    low = pd.Series([0, -1, -2, -1, 0, -1, -2, -1, 0], dtype=float)
    highs, lows = _fractals(high, low, 5)
    assert highs == [(2, 3.0), (6, 3.0)]
    assert lows == [(2, -2.0), (6, -2.0)]
    high_series, low_series = fractals(high, low, 5)
    assert high_series.dropna().tolist() == [3.0, 3.0]
    assert low_series.dropna().tolist() == [-2.0, -2.0]
    assert last_swings(high, low, 5) == (3.0, -2.0)


def test_yas_rejects_unsupported_symbol():
    try:
        SignalEngine("USDJPY")
    except ValueError as exc:
        assert "ONLY" in str(exc)
    else:
        raise AssertionError("USDJPY must not be enabled in YAS")



def test_latest_bullish_impulse_uses_nearest_preceding_low():
    from app.quant_lab.yas.signal_engine import _latest_bullish_impulse

    lows = [(2, 1.0), (8, 1.1), (14, 1.2)]
    highs = [(5, 1.3), (11, 1.4), (17, 1.5)]
    assert _latest_bullish_impulse(lows, highs) == ((14, 1.2), (17, 1.5))


def test_latest_bearish_impulse_uses_nearest_preceding_high():
    from app.quant_lab.yas.signal_engine import _latest_bearish_impulse

    highs = [(2, 1.5), (8, 1.4), (14, 1.3)]
    lows = [(5, 1.2), (11, 1.1), (17, 1.0)]
    assert _latest_bearish_impulse(highs, lows) == ((14, 1.3), (17, 1.0))


def test_yas_swing_reclaim_requires_directional_close_beyond_previous_extreme():
    from app.quant_lab.yas.signal_engine import _reversal_reclaim_confirmed

    bullish = pd.DataFrame({
        "open": [1.1000, 1.1010],
        "high": [1.1020, 1.1040],
        "low": [1.0990, 1.1005],
        "close": [1.1010, 1.1030],
    })
    bearish = pd.DataFrame({
        "open": [1.1030, 1.1020],
        "high": [1.1040, 1.1030],
        "low": [1.1010, 1.0990],
        "close": [1.1020, 1.1000],
    })
    no_reclaim = bullish.copy()
    no_reclaim.loc[1, ["open", "high", "low", "close"]] = [1.1010, 1.1025, 1.1005, 1.1020]

    assert _reversal_reclaim_confirmed(bullish, Direction.BUY)
    assert _reversal_reclaim_confirmed(bearish, Direction.SELL)
    assert not _reversal_reclaim_confirmed(no_reclaim, Direction.BUY)



def test_yas_frame_fingerprint_changes_when_same_timestamp_data_changes():
    from app.quant_lab.yas.signal_engine import _frame_fingerprint

    frame = bars(np.linspace(1.10, 1.15, 80), "5min")
    changed = frame.copy()
    changed.iloc[-1, changed.columns.get_loc("close")] += 0.00001
    assert frame.index[-1] == changed.index[-1]
    assert _frame_fingerprint(frame) != _frame_fingerprint(changed)
