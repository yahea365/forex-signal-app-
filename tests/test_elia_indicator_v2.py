from types import SimpleNamespace as Bar
from app.elia_indicator_v2 import elia_indicator_v2


def bars(n=110, drift=0.00015, width=0.00008):
    out, p = [], 1.1
    for i in range(n):
        c = p + drift
        out.append(Bar(open=p, high=max(p,c)+width, low=min(p,c)-width, close=c))
        p = c
    return out


def test_multiday_forecast_does_not_require_sbt_on_h4_d1():
    # Smooth directional history has no engineered sweep/trigger sequence.
    result = elia_indicator_v2({"H4": bars(drift=-0.0002), "D1": bars(drift=-0.0003)})
    assert result["multi_day"]["bias"] == "SELL"
    assert result["multi_day"]["status"] == "ELIA_FORECAST_DOWN"
    assert result["multi_day"]["is_entry_signal"] is False


def test_multiday_can_run_without_h1():
    result = elia_indicator_v2({"H4": bars(drift=0.0002), "D1": bars(drift=0.0003)})
    assert result["multi_day"]["bias"] == "BUY"


def test_scalp_is_evaluated_independently_of_higher_timeframes():
    result = elia_indicator_v2({"M15": bars(drift=0.0002),
                                "H4": bars(drift=-0.0002), "D1": bars(drift=-0.0003)})
    assert result["scalp"]["horizon"] == "SCALP_5_60M"
    assert result["scalp"]["status"] != "MISSING_TIMEFRAME_DATA"


def test_swing_reports_higher_timeframe_context():
    result = elia_indicator_v2({"H1": bars(), "H4": bars(drift=-0.0002),
                                "D1": bars(drift=-0.0003)})
    assert "higher_timeframe_context" in result["swing"]
    assert "H4" in result["swing"]["higher_timeframe_context"]


def test_high_spread_blocks_entry_horizon():
    result = elia_indicator_v2({"M15": bars()}, spreads={"M15": 0.01})
    assert result["scalp"]["status"] == "ELIA_WAIT"
    assert "COST_GATE_BLOCK" in result["scalp"]["reasons"]


def test_forecast_outputs_never_claim_probability_or_live_connection():
    result = elia_indicator_v2({"H1": bars(), "H4": bars(), "D1": bars()})
    assert result["multi_day"]["probability_claim"] is False
    assert result["safety"]["live_engine_connected"] is False
