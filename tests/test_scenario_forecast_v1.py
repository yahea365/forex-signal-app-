from types import SimpleNamespace as Bar
from app.scenario_forecast_v1 import scenario_forecast

def bars(n=100, drift=0.0001):
    out=[]; p=1.1
    for _ in range(n):
        c=p+drift
        out.append(Bar(open=p,high=max(p,c)+0.0002,low=min(p,c)-0.0002,close=c))
        p=c
    return out

def test_scenario_levels_are_defined_and_conditional():
    r=scenario_forecast(bars(),direction="BUY")
    assert r["state"]=="SCENARIOS_READY"
    assert r["leading_scenario"]=="BULLISH"
    assert r["bullish"]["trigger_above"] > r["reference_close"]
    assert r["is_entry_signal"] is False
    assert r["probability_claim"] is False

def test_bearish_leading_scenario():
    r=scenario_forecast(bars(drift=-0.0001),direction="SELL")
    assert r["leading_scenario"]=="BEARISH"
    assert r["bearish"]["trigger_below"] < r["reference_close"]

def test_neutral_keeps_all_three_scenarios():
    r=scenario_forecast(bars(),direction="WAIT")
    assert r["leading_scenario"]=="NEUTRAL"
    assert all(k in r for k in ("bullish","bearish","neutral"))

def test_invalid_or_short_data_waits():
    assert scenario_forecast(bars(10))["state"]=="UNKNOWN"
