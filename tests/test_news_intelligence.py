from datetime import datetime, timezone, timedelta
import math
import numpy as np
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
    assert set(result["phases"])=={"EURUSD","GBPUSD","USDJPY"}
    assert result["execution_enabled"] is False
    assert result["can_block_or_modify_signals"] is False
    assert evaluate_news_intelligence(snapshot)["engine_id"]=="NEWS-INTELLIGENCE-2"

def test_news_calendar_maps_japan_and_includes_usdjpy():
    engine=NewsEngine()
    now=datetime(2026,1,1,12,0,tzinfo=timezone.utc)
    snapshot={"news":{"events":[{"country":"Japan","impact":"High",
              "timestamp":(now+timedelta(minutes=10)).isoformat(),"title":"BoJ"}]}}
    events=engine._events_for(snapshot,"USDJPY")
    assert len(events)==1
    assert engine._event_currency(events[0][1])=="JPY"


def test_spike_detection_ignores_pre_release_candles():
    rows=[]
    for i in range(35):
        base=1.1000+i*0.00001
        rows.append({"ts":i*300000,"open":base,"high":base+0.0002,
                     "low":base-0.0002,"close":base+0.00001,"atr":0.0005})
    rows[25].update({"open":1.1000,"high":1.1020,"low":1.0998,
                     "close":1.1018,"atr":0.0005})
    model=NewsSpikeModel({"pip_size":0.0001})
    # Release is after the large candle; it must not be classified as a release spike.
    result=model.detect_spike(pd.DataFrame(rows),max_bars=20,event_ts_ms=rows[27]["ts"])
    assert result["detected"] is False
    # A new large candle after release is eligible.
    rows[33].update({"open":1.1000,"high":1.1020,"low":1.0998,
                     "close":1.1018,"atr":0.0005})
    result=model.detect_spike(pd.DataFrame(rows),max_bars=20,event_ts_ms=rows[27]["ts"])
    assert result["detected"] is True


def test_news_engine_exposes_exact_golden_window_and_no_fake_ofi():
    engine=NewsEngine()
    event=datetime(2026,1,1,12,0,tzinfo=timezone.utc)
    snapshot={"now_ms":int((event+timedelta(minutes=10)).timestamp()*1000),
              "bars":{"EURUSD":{"M5":[]}},
              "news":{"events":[{"currency":"USD","impact":"High",
                    "timestamp":event.isoformat(),"title":"US release"}]}}
    result=engine.evaluate(snapshot)
    item=result["phases"]["EURUSD"]
    assert item["golden_window"] is True
    assert item["action"]=="MONITOR_POST_RELEASE"
    assert result["execution_enabled"] is False


def test_merton_jump_diffusion_estimates_jump_posterior_from_pre_event_returns():
    model=NewsSpikeModel({"pip_size":0.0001})
    base=1.1000
    closes=[base+i*0.00001 for i in range(40)]
    pre_returns=pd.Series(closes).apply(float).pipe(lambda x: np.diff(np.log(x.to_numpy())))
    result=model.merton_jump_posterior(pre_returns, math.log(1.1020/closes[-1]))
    assert result["state"]=="READY"
    assert result["pre_event_samples"]>=20
    assert 0.0<=result["posterior_jump"]<=1.0
    assert result["estimator"]=="ROBUST_EMPIRICAL_MERTON_POISSON_GAUSSIAN"


def test_post_news_spike_requires_merton_posterior_and_uses_pre_event_atr():
    rows=[]
    for i in range(45):
        base=1.1000+i*0.00001
        rows.append({"ts":i*300000,"open":base,"high":base+0.0002,
                     "low":base-0.0002,"close":base+0.00001,"atr":0.0005})
    rows[-1].update({"open":1.1000,"high":1.1022,"low":1.0998,
                     "close":1.1020,"atr":0.0005})
    model=NewsSpikeModel({"pip_size":0.0001})
    result=model.detect_spike(pd.DataFrame(rows))
    assert result["detected"] is True
    assert result["model"]=="MERTON_JUMP_DIFFUSION"
    assert result["merton_jump_probability"]>=0.55
    assert result["merton"]["pre_event_samples"]>=20
