import lzma, struct
from datetime import datetime, timezone
from app.dukascopy_history_provider import _decode_day, _aggregate

def test_bi5_decoder_uses_big_endian_mid_price_and_day_offset():
    raw=struct.pack(">IIIff",1000,108010,108000,1.0,1.0)
    base=int(datetime(2026,1,1,tzinfo=timezone.utc).timestamp()*1000)
    ticks=_decode_day(lzma.compress(raw),base)
    assert ticks==[(base+1000,1.08005)]

def test_aggregate_returns_only_closed_candles():
    ticks=[(1000,1.0),(2000,1.1),(901000,1.2)]
    bars=_aggregate(ticks,900000,900000+900000-1)
    assert len(bars)==1
    assert bars[0]["open"]==1.0
    assert bars[0]["high"]==1.1
    assert bars[0]["close"]==1.1
    assert bars[0]["complete"] is True

import time
from app.dukascopy_history_provider import fetch_yahoo_m15

class FakeResponse:
    def __init__(self,payload): self.payload=payload
    def raise_for_status(self): return None
    def json(self): return self.payload

class FakeClient:
    def __init__(self,payload): self.payload=payload
    def get(self,*args,**kwargs): return FakeResponse(self.payload)

def test_yahoo_chart_adapter_builds_closed_real_m15_rows():
    now=int(time.time()*1000)
    stamps=[(now-600*900000+i*900000)//1000 for i in range(600)]
    values=[1.08+i*0.000001 for i in range(600)]
    payload={"chart":{"result":[{"timestamp":stamps,"indicators":{"quote":[{
        "open":values,"high":[v+0.0001 for v in values],
        "low":[v-0.0001 for v in values],"close":values}]}}]}}
    result=fetch_yahoo_m15(now_ms=now,client=FakeClient(payload))
    assert len(result["EURUSD"])==600
    assert len(result["GBPUSD"])==600
    assert result["EURUSD"][-1]["complete"] is True
