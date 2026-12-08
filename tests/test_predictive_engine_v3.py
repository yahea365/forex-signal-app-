from types import SimpleNamespace as B
from app.predictive_engine_v3 import predict_horizon, elia_predictive_engine_v3


def bars(n=130, drift=0.00012, width=0.00008):
    out=[]; p=1.1
    for i in range(n):
        c=p+drift
        out.append(B(open=p,high=max(p,c)+width,low=min(p,c)-width,close=c))
        p=c
    return out


def test_uptrend_forecast_and_risk_levels():
    r=predict_horizon(bars(), "SCALP_5_60M")
    assert r["bias"]=="BUY"
    assert r["stop_loss"]<r["entry_reference"]<r["take_profit"]
    assert r["probability_claim"] is False


def test_swing_late_sell_is_not_entry():
    r=predict_horizon(bars(drift=-0.0003,width=0.00003), "SWING")
    assert r["bias"] in ("SELL","NEUTRAL")
    if r["bias"]=="SELL":
        assert r["status"]!="ENTRY_READY" or "LATE_TREND_EXHAUSTION_WAIT_FOR_PULLBACK" not in r["reasons"]


def test_scalp_not_vetoed_by_opposite_daily_context():
    t={"M5":bars(drift=0.0002),"H1":bars(drift=-0.0001),"H4":bars(drift=-0.0002),"D1":bars(drift=-0.0003)}
    r=elia_predictive_engine_v3(t)
    assert r["scalp"]["bias"]=="BUY"
    assert r["scalp"]["horizon"]=="SCALP_5_60M"


def test_invalid_spread_waits_for_entry_but_keeps_direction():
    r=predict_horizon(bars(),"SCALP_5_60M",spread=0.1)
    assert r["bias"]=="BUY"
    assert r["is_entry_signal"] is False


def test_missing_timeframe_fails_safely():
    r=elia_predictive_engine_v3({})
    assert r["scalp"]["status"]=="WAIT"
    assert r["multi_day"]["is_entry_signal"] is False


def test_all_three_signal_horizons_have_same_blue_elia_badge():
    r=elia_predictive_engine_v3({"M5":bars(),"H1":bars(),"H4":bars(),"D1":bars()})
    for key in ("scalp","swing","multi_day"):
        assert r[key]["source_label"]=="Elia"
        assert r[key]["source_color"]=="#168BFF"
        assert r[key]["source_badge"]=="ELIA"
