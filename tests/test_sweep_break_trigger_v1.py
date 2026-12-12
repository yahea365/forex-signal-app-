from types import SimpleNamespace
from app.sweep_break_trigger_v1 import sweep_break_trigger


def bars(rows):
    return [SimpleNamespace(open=o, high=h, low=l, close=c) for o,h,l,c in rows]


def test_short_history_waits():
    assert sweep_break_trigger(bars([(1,1.1,.9,1)]*10))["bias"] == "WAIT"


def test_invalid_ohlc_waits():
    data = [(1,1.1,.9,1)]*30
    data[-1] = (1, .8, .9, 1)
    assert sweep_break_trigger(bars(data))["state"] == "UNKNOWN"


def test_sweep_without_later_break_is_not_entry():
    data = [(1.0,1.01,.99,1.0)]*30
    data[18] = (1.0,1.02,.97,.99)  # low sweep/reclaim candidate
    data[19] = (0.99,1.005,.98,1.0)
    data[-1] = (1.0,1.005,.99,1.001)
    result = sweep_break_trigger(bars(data), left=2, right=2, atr_period=5)
    assert result["bias"] == "WAIT"


def test_same_bar_cannot_be_sweep_and_trigger():
    data = [(1.0,1.01,.99,1.0)]*30
    data[-1] = (1.0,1.03,.96,1.025)
    result = sweep_break_trigger(bars(data), left=2, right=2, atr_period=5)
    assert result["bias"] == "WAIT"

def test_confirmed_sweep_then_later_break_triggers_buy():
    data = [(1.0, 1.01, 0.99, 1.0) for _ in range(30)]
    data[10] = (1.0, 1.005, 0.98, 0.995)  # pivot low
    data[22] = (0.99, 1.005, 0.97, 0.995)  # later sweep and reclaim
    data[-1] = (1.01, 1.04, 1.005, 1.03)  # later close through structure
    result = sweep_break_trigger(bars(data), left=2, right=2, atr_period=5)
    assert result["state"] == "BULLISH_SBT_CONFIRMED"
    assert result["bias"] == "BUY"
