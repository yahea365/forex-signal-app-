from app.quant_lab.predictive_models import build_cycle_features, model_readiness, chronological_split, build_supervised_dataset, walk_forward_indices, classification_metrics
from app.quant_lab.forward_ledger import record_forecast, resolve_forecast, ledger_metrics

def test_four_family_feature_builder():
    bars=[]
    for i in range(80):
        c=1.1+i*0.00001
        bars.append({"open":c-0.00002,"high":c+0.00005,"low":c-0.00005,"close":c,"volume":100+i})
    snap={"bars":{"EURUSD":{"M15":bars,"H1":bars,"D1":bars}}}
    for cycle in ("SCALP","SWING","MULTI_DAY","REVERSAL"):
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
    snap={"bars":{"EURUSD":{"M15":bars}}}
    out=build_supervised_dataset(snap,"EURUSD","SCALP",sequence_length=12)
    assert out["samples"]>=40
    assert len(out["X"][0])==12
    assert set(out["y"]).issubset({0,1,2})
    assert out["endpoints"]==sorted(out["endpoints"])


def test_purged_split_and_expanding_walk_forward():
    from app.quant_lab.predictive_models import chronological_split
    X=list(range(300)); y=list(range(300))
    (xt,_),(xv,_),(xs,_)=chronological_split(X,y,purge_gap=8)
    assert xv[0]-xt[-1] > 8
    assert xs[0]-xv[-1] > 8
    folds=walk_forward_indices(500,min_train=160,validation_size=40,test_size=40,step=40,purge_gap=5)
    assert len(folds)>=3
    for fold in folds:
        assert fold["validation"][0]-fold["train"][1] == 5
        assert fold["test"][0]-fold["validation"][1] == 5


def test_historical_dataset_does_not_backfill_current_macro_context():
    bars=[]
    for i in range(110):
        close=1.1+i*0.00001
        bars.append({"open":close-0.00001,"high":close+0.00008,
                     "low":close-0.00008,"close":close,"volume":100+i})
    snap={"bars":{"EURUSD":{"M15":bars}},
          "dxy":{"trend":"BUY","source":"current-only"},
          "rate_differentials":{"US":{"yield_pct":4.2,"ts":9999999999999,"source":"x"}},
          "news":{"events":[{"pair_bias":"positive","raw_surprise":99}]}}
    out=build_supervised_dataset(snap,"EURUSD","SCALP",sequence_length=12)
    assert out["samples"]>=40
    assert all(row[9]==0 and row[10]==0 and row[11]==0
               for sample in out["X"] for row in sample)


def test_ledger_rejects_nan_and_negative_costs(tmp_path):
    db=str(tmp_path/"invalid.sqlite")
    base={"symbol":"EURUSD","cycle":"SCALP","horizon":"15m",
          "reference_price":1.08,"probabilities":{"DOWN":.2,"FLAT":.3,"UP":.5}}
    bad=dict(base,reference_price=float("nan"))
    assert record_forecast(bad,db)["state"]=="INVALID"
    bad=dict(base,spread_pips=-1)
    assert record_forecast(bad,db)["state"]=="INVALID"


def test_news_context_contract_supplies_post_release_fields():
    from news_signal_context_v1 import build_news_signal_context
    event_at=1_800_000_000_000
    now=event_at+11*60_000
    bars=[
        {"ts":event_at-5*60_000,"complete":True,"close":1.1000},
        {"ts":event_at,"complete":True,"close":1.1010},
    ]
    news={"events":[{"name":"CPI","currency":"USD","impact":"high",
          "event_at_ms":event_at,"actual":3.2,"forecast":3.0,
          "actual_published_at_ms":event_at+1000,"currency_bias":"positive"}]}
    out=build_news_signal_context(news,"EURUSD",{"M5":bars},now)
    event=out["events"][0]
    assert event["actual_forecast_available"] is True
    assert event["pair_bias"]=="negative"
    assert event["reaction"]["status"]=="measured"
    assert event["reaction"]["direction"]=="UP"


def test_classification_metrics_include_balanced_and_brier_scores():
    m=classification_metrics([0,1,2],[0,1,1],
        [[.8,.1,.1],[.1,.8,.1],[.1,.7,.2]])
    assert m["accuracy"]==round(2/3,4)
    assert "balanced_accuracy" in m
    assert "multiclass_brier" in m
    assert len(m["confusion_matrix"])==3


def test_model_artifacts_without_directional_validation_are_quarantined(tmp_path):
    import json
    from app.quant_lab.predictive_models import predict_from_trained_artifacts
    report={"results":[{"symbol":"EURUSD","cycle":"SCALP",
        "cnn_bilstm":{"trained":True,"artifact":"weak.pt","inference_eligible":False},
        "xgboost":{"trained":False,"inference_eligible":False}}]}
    (tmp_path/"training_report.json").write_text(json.dumps(report))
    bars=[]
    for i in range(70):
        close=1.1+i*0.00001
        bars.append({"open":close-0.00001,"high":close+0.00006,
                     "low":close-0.00006,"close":close,"volume":0})
    snap={"bars":{"EURUSD":{"M15":bars}}}
    out=predict_from_trained_artifacts(snap,"EURUSD","SCALP",str(tmp_path),
                                       verified_models=["cnn_bilstm"])
    assert out["state"]=="NO_RESEARCH_MODEL_PASSED_VALIDATION"
    assert out["trade_vote"] is False
    assert out["models"]=={}



def test_forward_ledger_uses_usdjpy_pip_cost_and_migrates_legacy_database(tmp_path):
    import sqlite3
    db = str(tmp_path / "legacy-ledger.sqlite")
    con = sqlite3.connect(db)
    con.execute("""CREATE TABLE forecasts(
        id TEXT PRIMARY KEY, created_ms INTEGER NOT NULL, symbol TEXT NOT NULL,
        cycle TEXT NOT NULL, horizon TEXT NOT NULL, reference_price REAL NOT NULL,
        probabilities_json TEXT NOT NULL, model_versions_json TEXT NOT NULL,
        spread_pips REAL, slippage_pips REAL, outcome_return REAL,
        outcome_class TEXT, resolved_ms INTEGER)""")
    con.commit()
    con.close()

    recorded = record_forecast({
        "symbol": "USDJPY", "cycle": "SWING", "horizon": "8h",
        "reference_price": 155.123,
        "probabilities": {"DOWN": .2, "FLAT": .2, "UP": .6},
        "spread_pips": 1.0, "slippage_pips": .5,
    }, db)
    assert recorded["state"] == "RECORDED"
    resolved = resolve_forecast(recorded["id"], .02, db)
    assert resolved["state"] == "RESOLVED"
    assert resolved["pip_size"] == .01
    assert abs(resolved["estimated_cost_return"] - .015) < 1e-12
    assert abs(resolved["net_outcome_return"] - .005) < 1e-12


def test_reversal_forecast_ledger_is_supported(tmp_path):
    db = str(tmp_path / "reversal-ledger.sqlite")
    result = record_forecast({
        "symbol": "EURUSD", "cycle": "REVERSAL", "horizon": "4h",
        "reference_price": 1.1000,
        "probabilities": {"DOWN": .25, "FLAT": .25, "UP": .50},
        "spread_pips": .8, "slippage_pips": .2,
    }, db)
    assert result["state"] == "RECORDED"
    resolved = resolve_forecast(result["id"], .001, db)
    assert resolved["state"] == "RESOLVED"
    assert ledger_metrics(db)["resolved"] == 1
