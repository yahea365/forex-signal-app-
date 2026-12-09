from types import SimpleNamespace as Bar
from app.forward_math_candle_engine_v1 import analyze_forward_math_candles, analyze_multitimeframe_forward_math


def make_bars(n=100, drift=0.0001, width=0.00012):
    rows = []
    p = 1.1
    for i in range(n):
        d = drift
        c = p + d
        rows.append(Bar(open=p, high=max(p, c) + width, low=min(p, c) - width, close=c))
        p = c
    return rows


def test_short_or_invalid_history_fails_closed():
    assert analyze_forward_math_candles(make_bars(15))["state"] == "UNKNOWN"
    bad = make_bars()
    bad[-1] = Bar(open=1.1, high=1.0, low=1.2, close=1.1)
    assert analyze_forward_math_candles(bad)["state"] == "UNKNOWN"


def test_derivative_and_integral_diagnostics_are_reported_without_probability_claim():
    result = analyze_forward_math_candles(make_bars())
    assert "slope_short_atr_per_bar" in result["math"]
    assert "pressure_integral" in result["math"]
    assert result["probability_claim"] is False
    assert result["trade_signal"] is False


def test_upward_impulse_is_not_mislabeled_as_buy_pullback():
    result = analyze_forward_math_candles(make_bars(drift=0.0002))
    assert result["impulse"]["direction"] == "UP"
    assert result["bias"] in ("WAIT", "SELL")


def test_multitimeframe_outputs_are_separate_and_non_executable():
    result = analyze_multitimeframe_forward_math(make_bars(), make_bars(), make_bars())
    assert set(result["timeframes"]) == {"M5", "M15", "H1"}
    assert result["trade_signal"] is False



def test_down_impulse_followed_by_closed_bullish_reversal_is_confirmed_pullback():
    rows = []
    p = 1.12
    for i in range(80):
        if i < 70:
            d = -0.00020
        elif i < 73:
            d = -0.00003
        elif i < 79:
            d = 0.00012
        else:
            d = 0.00030
        c = p + d
        width = 0.000025
        rows.append(Bar(open=p, high=max(p, c) + width,
                        low=min(p, c) - width, close=c))
        p = c
    result = analyze_forward_math_candles(rows)
    assert result["impulse"]["direction"] == "DOWN"
    assert result["state"] == "PULLBACK_CONFIRMED"
    assert result["bias"] == "BUY"
    assert result["confirmation"]["closed_structure_break"] is True
