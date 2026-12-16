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
    assert not duplicate.is_valid
    assert duplicate.reason == "DUPLICATE_CLOSED_BAR"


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


def test_swing_emits_only_from_confirmed_bullish_fib_leg():
    close = pd.Series(
        list(np.linspace(1.0, 1.08, 68))
        + [1.078, 1.075, 1.070, 1.075, 1.080, 1.090, 1.105, 1.120, 1.110, 1.100]
        + list(np.linspace(1.099, 1.08905, 22)),
        dtype=float,
    )
    frame = pd.DataFrame({
        "open": close,
        "high": close + 0.0002,
        "low": close - 0.0002,
        "close": close,
    })
    frame.index = pd.date_range("2026-01-01", periods=len(frame), freq="4h", tz="UTC")
    signal = SignalEngine("EURUSD").swing_signal(frame)
    assert signal.is_valid
    assert signal.direction is Direction.BUY
    assert signal.mode is Mode.SWING
    assert signal.sl < signal.entry < signal.tp
    assert signal.reward_risk == 2.0
    assert signal.state == "RESEARCH_SIGNAL"
    assert signal.to_dict()["execution_enabled"] is False


def test_swing_rejects_non_chronological_or_duplicate_bars():
    close = pd.Series(np.linspace(1.05, 1.10, 80), dtype=float)
    frame = pd.DataFrame({
        "open": close,
        "high": close + 0.0002,
        "low": close - 0.0002,
        "close": close,
    })
    frame.index = pd.date_range("2026-01-01", periods=len(frame), freq="4h", tz="UTC")
    shuffled = frame.copy()
    shuffled.index = list(shuffled.index[:-1]) + [shuffled.index[-2]]
    result = SignalEngine("GBPUSD").swing_signal(shuffled)
    assert not result.is_valid
    assert result.reason == "BARS_NOT_STRICTLY_CHRONOLOGICAL"
