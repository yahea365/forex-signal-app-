import time\nfrom app.probabilistic_forecast_v1 import forecast_snapshot, forecast_symbol

def make_snapshot(n=260):
    bars={}
    for symbol,start in (("EURUSD",1.08),("GBPUSD",1.27)):
        rows=[]; p=start
        for i in range(n):
            change=.000035+(.00002 if i%9<5 else -.000018)
            o=p;c=p+change
            rows.append({"ts":int(time.time()*1000)-900000*(n-i),"open":o,"high":max(o,c)+.00008,
                         "low":min(o,c)-.00008,"close":c});p=c
        bars[symbol]={"M15":rows}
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
    snap["bars"]["EURUSD"]["M15"]=[{"ts":1,"open":1,"high":.5,"low":.8,"close":1}]
    assert forecast_symbol(snap,"EURUSD")["state"]=="WAIT"
