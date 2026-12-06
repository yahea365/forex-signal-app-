import pytest
from market_candle_pipeline_step52 import MarketCandlePipeline
NOW=1_799_971_200_000
D={"M5":300_000,"M15":900_000,"H1":3_600_000,"H4":14_400_000,"D1":86_400_000}

def data():
    return {tf:[{"ts":NOW-3*d+i*d,"open":1.1,"high":1.11,"low":1.09,"close":1.105,"complete":True} for i in range(3)] for tf,d in D.items()}

def test_complete_candle_map_healthy_but_not_signal_permission():
    r=MarketCandlePipeline().process(symbol="EURUSD",bars=data(),now_utc_ms=NOW)
    assert r["status"]=="HEALTHY" and r["signal_eligible"] is False

def test_missing_timeframe_forces_wait():
    b=data(); b.pop("H4")
    assert MarketCandlePipeline().process(symbol="GBPUSD",bars=b,now_utc_ms=NOW)["status"]=="WAIT"

def test_unsupported_symbol_rejected():
    with pytest.raises(ValueError): MarketCandlePipeline().process(symbol="BTCUSD",bars=data(),now_utc_ms=NOW)
