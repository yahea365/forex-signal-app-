from datetime import datetime, timezone, timedelta
import pandas as pd

from app.quant_lab.news.news_engine import NewsEngine, evaluate_news_intelligence
from app.quant_lab.news.pre_news import PreNewsPredictor
from app.quant_lab.news.post_news import NewsSpikeModel


def test_phase_boundaries_are_explicit():
    engine=NewsEngine()
    event=datetime(2026,1,1,12,0,tzinfo=timezone.utc)
    assert engine.phase_for(event-timedelta(minutes=30),event)=="PRE_NEWS"
    assert engine.phase_for(event-timedelta(minutes=1),event)=="FREEZE"
    assert engine.phase_for(event+timedelta(minutes=2,seconds=59),event)=="FREEZE"
    assert engine.phase_for(event+timedelta(minutes=3),event)=="POST_NEWS"
    assert engine.phase_for(event+timedelta(minutes=61),event)=="OUTSIDE"


def test_pre_news_never_fabricates_ofi_without_bid_ask_size():
    predictor=PreNewsPredictor({"pip_size":0.0001})
    ticks=pd.DataFrame([{"bid_price":1.1,"ask_price":1.1001} for _ in range(30)])
    candles=pd.DataFrame([{"open":1.1,"high":1.101,"low":1.099,"close":1.1005} for _ in range(30)])
    result=predictor.predict(ticks,candles)
    assert result["ofi_data_state"]=="MISSING_REAL_BID_ASK_SIZE"
    assert result["actionable"] is False
    assert result["execution_enabled"] is False


def test_post_news_spike_detection_and_reference_plan():
    rows=[]
    for i in range(30):
        base=1.1000+i*0.00001
        rows.append({"ts":i*300000,"open":base,"high":base+0.0003,
                     "low":base-0.0003,"close":base+0.00002,"atr":0.0005,
                     "volume":100+i})
    rows[-2]["close"]=1.1000
    rows[-1].update({"open":1.1000,"high":1.1022,"low":1.0998,
                     "close":1.1020,"atr":0.0005,"volume":50})
    frame=pd.DataFrame(rows)
    model=NewsSpikeModel({"pip_size":0.0001})
    spike=model.detect_spike(frame)
    assert spike["detected"] is True
    assert spike["spike_atr_ratio"]>2
    plan=model.generate_entry_zones(spike,frame,1.0)
    assert plan["direction"]=="BUY"
    assert plan["execution_enabled"] is False
    assert 0.35<=plan["retrace_pct"]<=0.50


def test_snapshot_engine_returns_shadow_only_for_both_pairs():
    now=datetime(2026,1,1,12,0,tzinfo=timezone.utc)
    snapshot={"now_ms":int(now.timestamp()*1000),"bars":{"EURUSD":{"M5":[]},"GBPUSD":{"M5":[]}},
              "news":{"events":[]}}
    result=NewsEngine().evaluate(snapshot,now)
    assert set(result["phases"])=={"EURUSD","GBPUSD"}
    assert result["execution_enabled"] is False
    assert result["can_block_or_modify_signals"] is False
    assert evaluate_news_intelligence(snapshot)["engine_id"]=="NEWS-INTELLIGENCE-1"
