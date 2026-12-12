from types import SimpleNamespace
from app.elia_indicator_v1 import elia_indicator


def bars(n=110, drift=0.00015):
    out=[]
    p=1.1
    for i in range(n):
        o=p
        c=p+drift
        out.append(SimpleNamespace(open=o, high=max(o,c)+0.00008,
                                   low=min(o,c)-0.00008, close=c))
        p=c
    return out


def test_missing_data_waits():
    result=elia_indicator({})
    assert result["scalp"]["status"] == "ELIA_WAIT"
    assert result["safety"]["live_engine_connected"] is False


def test_scalp_is_independent_of_higher_timeframe():
    # A local scalp view is evaluated even if H4/D1 are absent or disagree.
    result=elia_indicator({"M15": bars(drift=0.0002), "H4": bars(drift=-0.0002),
                           "D1": bars(drift=-0.0002)})
    assert result["scalp"]["horizon"] == "SCALP_5_60M"
    assert result["scalp"]["status"] in {"ELIA_WAIT","ELIA_EARLY","ELIA_BUY","ELIA_SELL","ELIA_REVERSAL"}


def test_high_spread_blocks_scalp():
    data=bars()
    # Deliberately enormous spread relative to ATR.
    result=elia_indicator({"M15": data}, spreads={"M15": 0.01})
    assert result["scalp"]["status"] == "ELIA_WAIT"
    assert "COST_GATE_BLOCK" in result["scalp"]["reasons"]


def test_early_watch_never_becomes_directional_entry_without_trigger():
    # Smooth low-range bars provide valid data but no structure trigger.
    result=elia_indicator({"M15": bars()})
    assert result["scalp"]["status"] != "ELIA_BUY"
    assert result["scalp"]["status"] != "ELIA_SELL"


def test_output_never_claims_probability():
    result=elia_indicator({"M15": bars(), "H1": bars(), "H4": bars(), "D1": bars()})
    assert result["scalp"]["probability_claim"] is False
    assert result["swing"]["probability_claim"] is False
    assert result["multi_day"]["probability_claim"] is False
