import time
from app.elia_predictive_ai_v1 import predictive_ai_snapshot, predict_symbol

def make_snapshot(n=700):
    bars={}
    base_ts=int(time.time()*1000)-900000
    for symbol,start in (("EURUSD",1.08),("GBPUSD",1.27)):
        rows=[]; p=start
        for i in range(n):
            change=(0.000025 if (i//35)%2==0 else -0.00002) + (0.00004 if i%7<3 else -0.00003)
            o=p;c=p+change
            rows.append({"ts":base_ts-900000*(n-i-1),"open":o,
                         "high":max(o,c)+0.00008,"low":min(o,c)-0.00008,"close":c})
            p=c
        bars[symbol]={"M15":rows}
    return {"bars":bars}

def test_predictive_ai_has_three_capabilities_and_no_execution():
    result=predictive_ai_snapshot(make_snapshot())
    assert result["execution_enabled"] is False
    assert set(result["capabilities"]) == {"direction_before_move","early_reversal_risk","abstain_when_uncertain"}
    for symbol in ("EURUSD","GBPUSD"):
        item=result["symbols"][symbol]
        assert item["reversal_risk_pct"] is not None
        assert set(item["horizons"]) == {"30m","4h","24h"}
        for horizon in item["horizons"].values():
            if horizon.get("state")=="PREDICTION":
                total=horizon["probability_down_pct"]+horizon["probability_flat_pct"]+horizon["probability_up_pct"]
                assert 99 <= total <= 101

def test_insufficient_data_silences():
    assert predict_symbol(make_snapshot(200),"EURUSD")["state"]=="WAIT"

def test_invalid_snapshot_never_predicts():
    assert predictive_ai_snapshot(None)["state"]=="WAIT"
