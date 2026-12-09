from app.quant_lab.predictive_models import build_cycle_features, model_readiness, chronological_split, build_supervised_dataset
from app.quant_lab.forward_ledger import record_forecast, resolve_forecast, ledger_metrics

def test_three_cycle_feature_builder():
    bars=[]
    for i in range(80):
        c=1.1+i*0.00001
        bars.append({"open":c-0.00002,"high":c+0.00005,"low":c-0.00005,"close":c,"volume":100+i})
    snap={"bars":{"EURUSD":{"M5":bars,"H1":bars,"D1":bars}}}
    for cycle in ("SCALP","SWING","MULTI_DAY"):
        out=build_cycle_features(snap,"EURUSD",cycle)
        assert out["state"]=="FEATURES_READY"
        assert len(out["features"])==len(out["feature_names"])
        assert out["model_status"]=="NOT_TRAINED"

def test_chronological_split_preserves_order():
    X=list(range(100)); y=list(range(100))
    (a,_),(b,_),(c,_)=chronological_split(X,y)
    assert a[-1]<b[0]<c[0]

def test_forward_ledger_record_resolve_metrics(tmp_path):
    db=str(tmp_path/"ledger.sqlite")
    r=record_forecast({"symbol":"EURUSD","cycle":"SWING","horizon":"8h",
       "reference_price":1.08,"probabilities":{"DOWN":.2,"FLAT":.2,"UP":.6},
       "spread_pips":0.8,"slippage_pips":0.1},db)
    assert r["state"]=="RECORDED"
    assert resolve_forecast(r["id"],.001,db)["state"]=="RESOLVED"
    m=ledger_metrics(db)
    assert m["resolved"]==1 and m["state"]=="METRICS_AVAILABLE"

def test_supervised_dataset_is_chronological_and_labeled():
    bars=[]
    for i in range(110):
        c=1.1+i*0.00002
        bars.append({"open":c-0.00001,"high":c+0.00008,"low":c-0.00008,"close":c,"volume":100+i})
    snap={"bars":{"EURUSD":{"M5":bars}}}
    out=build_supervised_dataset(snap,"EURUSD","SCALP",sequence_length=12)
    assert out["samples"]>=40
    assert len(out["X"][0])==12
    assert set(out["y"]).issubset({0,1,2})
    assert out["endpoints"]==sorted(out["endpoints"])
