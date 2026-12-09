import time
from app.probabilistic_forecast_v1 import forecast_snapshot, forecast_symbol

def make_snapshot(n=260):
    bars={}
    now=int(time.time()*1000)
    for symbol,start in (("EURUSD",1.08),("GBPUSD",1.27)):
        frames={}
        for timeframe,duration in (("M15",900000),("H1",3600000),("H4",14400000)):
            rows=[]; p=start
            for i in range(n):
                change=.000035+(.00002 if i%9<5 else -.000018)
                o=p;c=p+change
                rows.append({"ts":now-duration*(n-i),"open":o,"high":max(o,c)+.00008,
                             "low":min(o,c)-.00008,"close":c});p=c
            frames[timeframe]=rows
        bars[symbol]=frames
    return {"bars":bars,"dxy":{"trend":"UNKNOWN"},"news":{"status":"UNKNOWN"}}

def test_forecast_multi_horizon_and_probability_sums():
    result=forecast_snapshot(make_snapshot())
    assert result["state"]=="AVAILABLE"
    for s in ("EURUSD","GBPUSD"):
        item=result["symbols"][s]
        assert set(("6h","24h","3d","7d","14d","30d"))<=set(item["horizons"])
        assert item["calibration"]=="NOT_CALIBRATED"
        for h in item["horizons"].values():
            total=h["model_probability_up_pct"]+h["model_probability_down_pct"]+h["model_probability_flat_pct"]
            assert 99<=total<=101
            assert h["price_interval_80"][0]<=h["median_price"]<=h["price_interval_80"][1]

def test_insufficient_data_fails_closed():
    assert forecast_snapshot(None)["state"]=="WAIT"
    assert forecast_symbol(make_snapshot(80),"EURUSD")["state"]=="WAIT"

def test_invalid_ohlc_does_not_create_prediction():
    snap=make_snapshot(200)
    invalid = [{"ts": 1, "open": 1, "high": .5, "low": .8, "close": 1}]
    for timeframe in ("M15", "H1", "H4"):
        snap["bars"]["EURUSD"][timeframe] = invalid
    assert forecast_symbol(snap,"EURUSD")["state"]=="WAIT"



def test_long_horizons_do_not_extrapolate_m15_history():
    result = forecast_symbol(make_snapshot(170), "EURUSD")
    assert result["horizons"]["6h"]["timeframe"] == "M15"
    assert result["horizons"]["24h"]["timeframe"] == "M15"
    assert result["horizons"]["3d"]["timeframe"] == "H1"
    assert result["horizons"]["7d"]["timeframe"] == "H4"
    assert result["horizons"]["30d"]["state"] == "WAIT"
    assert result["horizons"]["30d"]["bars_required"] == 180



def test_dxy_usd_strength_adjusts_eurusd_gbpusd_forecast_in_expected_direction():
    bullish_usd = make_snapshot()
    bullish_usd["dxy"] = {"status": "valid", "trend": "BULLISH"}
    bearish_usd = make_snapshot()
    bearish_usd["dxy"] = {"status": "valid", "trend": "BEARISH"}

    strong = forecast_symbol(bullish_usd, "EURUSD")
    weak = forecast_symbol(bearish_usd, "EURUSD")
    assert strong["dxy_context"]["effect_on_eur_gbp"] == "BEARISH"
    assert weak["dxy_context"]["effect_on_eur_gbp"] == "BULLISH"
    assert strong["horizons"]["6h"]["dxy_adjustment_per_bar"] < 0
    assert weak["horizons"]["6h"]["dxy_adjustment_per_bar"] > 0
