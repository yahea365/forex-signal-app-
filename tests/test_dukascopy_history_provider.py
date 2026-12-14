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

def test_continuous_m5_tail_stops_at_missing_real_candle():
    from app.dukascopy_history_provider import _continuous_m5_tail
    base = int(datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc).timestamp() * 1000)
    rows = []
    for i in range(12):
        ts = base + i * 300000
        if i >= 8:
            ts += 300000
        price = 155.0 + i * .001
        rows.append({"ts": ts, "open": price, "high": price + .002,
                     "low": price - .002, "close": price, "complete": True})
    tail = _continuous_m5_tail(rows)
    assert len(tail) == 4
    assert tail[0]["ts"] == rows[8]["ts"]


def test_dukascopy_m5_builder_uses_real_jpy_ticks_and_closed_buckets():
    from app.dukascopy_history_provider import fetch_dukascopy_m5
    now = int(datetime(2026, 1, 3, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
    raw = b"".join([
        struct.pack(">IIIff", 1000, 155123, 155113, 1.0, 1.0),
        struct.pack(">IIIff", 301000, 155223, 155213, 1.0, 1.0),
    ])
    class Bi5Response:
        status_code = 200
        content = lzma.compress(raw)
        def raise_for_status(self): return None
    class Bi5Client:
        def get(self, *args, **kwargs): return Bi5Response()
    result = fetch_dukascopy_m5(days=1, now_ms=now, client=Bi5Client())
    assert len(result["USDJPY"]) == 2
    assert result["USDJPY"][0]["close"] == 155.118
    assert result["USDJPY"][1]["close"] == 155.218
    assert all(row["complete"] is True for row in result["USDJPY"])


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


def test_continuous_tail_keeps_real_rows_and_stops_at_intraday_gap():
    from app.dukascopy_history_provider import _continuous_m15_tail
    base = int(datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc).timestamp() * 1000)
    rows = []
    for i in range(600):
        ts = base + i * 900000
        if i >= 550:
            ts += 2 * 900000  # a real missing-data gap; never fabricate the missing bars
        price = 1.08 + i * 0.000001
        rows.append({"ts": ts, "open": price, "high": price + .0001,
                     "low": price - .0001, "close": price})
    tail = _continuous_m15_tail(rows)
    assert len(tail) == 50
    assert tail[0]["ts"] == rows[550]["ts"]
    assert tail[-1]["ts"] == rows[-1]["ts"]


def test_yahoo_history_partial_pair_does_not_discard_other_pair():
    import time
    from app.dukascopy_history_provider import fetch_yahoo_m15
    now = int(time.time() * 1000)
    stamps = [(now - 20 * 900000 + i * 900000) // 1000 for i in range(20)]
    values = [1.08 + i * .000001 for i in range(20)]
    payload = {"chart": {"result": [{"timestamp": stamps, "indicators": {"quote": [{
        "open": values, "high": [v + .0001 for v in values],
        "low": [v - .0001 for v in values], "close": values}]}}]}}
    class PartialClient:
        def get(self, url, **kwargs):
            if "GBPUSD" in url:
                raise __import__("httpx").HTTPError("simulated GBP feed outage")
            return FakeResponse(payload)
    result = fetch_yahoo_m15(now_ms=now, client=PartialClient())
    assert len(result["EURUSD"]) == 20
    assert result["GBPUSD"] == []

def test_usdjpy_bi5_decoder_uses_three_decimal_point_scale():
    raw=struct.pack(">IIIff",1000,155123,155113,1.0,1.0)
    base=int(datetime(2026,1,1,tzinfo=timezone.utc).timestamp()*1000)
    ticks=_decode_day(lzma.compress(raw),base,point=1000)
    assert ticks==[(base+1000,155.118)]



def test_dukascopy_latest_quote_returns_real_fresh_usdjpy_bid_ask():
    from app.dukascopy_history_provider import fetch_dukascopy_latest_quote
    now = int(datetime(2026, 1, 3, 12, 0, 30, tzinfo=timezone.utc).timestamp() * 1000)
    base = int(datetime(2026, 1, 3, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
    raw = b"".join([
        struct.pack(">IIIff", 20_000, 155123, 155113, 1.0, 1.0),
        struct.pack(">IIIff", 28_000, 155223, 155213, 1.0, 1.0),
    ])
    class Bi5Response:
        status_code = 200
        content = lzma.compress(raw)
        def raise_for_status(self): return None
    class Bi5Client:
        def get(self, url, *args, **kwargs):
            assert url.endswith("/12h_ticks.bi5")
            return Bi5Response()
    quote = fetch_dukascopy_latest_quote(symbol="USDJPY", now_ms=now, client=Bi5Client())
    assert quote["bid"] == 155.213
    assert quote["ask"] == 155.223
    assert quote["ts"] == base + 28_000
    assert quote["source"] == "Dukascopy real-time tick"
    assert quote["spread_pips"] == 1.0


def test_dukascopy_latest_quote_rejects_stale_ticks():
    from app.dukascopy_history_provider import fetch_dukascopy_latest_quote
    now = int(datetime(2026, 1, 3, 12, 0, 30, tzinfo=timezone.utc).timestamp() * 1000)
    raw = struct.pack(">IIIff", 3_450_000, 155123, 155113, 1.0, 1.0)
    class EmptyResponse:
        status_code = 404
        content = b""
        def raise_for_status(self): return None
    class Bi5Response:
        status_code = 200
        content = lzma.compress(raw)
        def raise_for_status(self): return None
    class Bi5Client:
        def get(self, url, *args, **kwargs):
            return EmptyResponse() if url.endswith("/12h_ticks.bi5") else Bi5Response()
    assert fetch_dukascopy_latest_quote(symbol="USDJPY", now_ms=now, client=Bi5Client()) is None
