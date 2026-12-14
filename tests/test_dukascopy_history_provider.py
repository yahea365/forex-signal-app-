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



def test_bid_ask_decoder_preserves_both_sides_and_unknown_availability():
    from app.dukascopy_history_provider import _decode_day_bid_ask
    raw = struct.pack(">IIIff", 1000, 108010, 108000, 2.5, 3.5)
    base = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    ticks = _decode_day_bid_ask(lzma.compress(raw), base)
    assert len(ticks) == 1
    assert ticks[0]["bid"] == 1.08
    assert ticks[0]["ask"] == 1.0801
    assert ticks[0]["event_ts_ms"] == base + 1000
    assert ticks[0]["bid_volume"] == 3.5
    assert ticks[0]["ask_volume"] == 2.5
    assert ticks[0]["availability_ts_ms"] is None
    assert ticks[0]["availability_status"] == "UNKNOWN_ARCHIVE_RETRIEVAL_TIME"


def test_bid_ask_tick_iterator_is_day_bounded_and_excludes_future_ticks():
    from app.dukascopy_history_provider import iter_dukascopy_bid_ask_ticks
    now = int(datetime(2026, 1, 3, 0, 0, 3, tzinfo=timezone.utc).timestamp() * 1000)
    raw = b"".join([
        struct.pack(">IIIff", 1000, 108010, 108000, 1.0, 1.0),
        struct.pack(">IIIff", 5000, 108020, 108010, 1.0, 1.0),
    ])
    class Bi5Response:
        status_code = 200
        content = lzma.compress(raw)
        def raise_for_status(self): return None
    class Bi5Client:
        def __init__(self): self.calls = []
        def get(self, url, **kwargs):
            self.calls.append(url)
            return Bi5Response()
    client = Bi5Client()
    ticks = list(iter_dukascopy_bid_ask_ticks(
        symbols=("EURUSD",), days=1, now_ms=now, client=client))
    assert len(client.calls) == 1
    assert len(ticks) == 1
    assert ticks[0]["bid"] == 1.08
    assert ticks[0]["ask"] == 1.0801
    assert ticks[0]["event_ts_ms"] <= now
    assert ticks[0]["availability_ts_ms"] is None


def test_bid_ask_decoder_uses_jpy_price_scale():
    from app.dukascopy_history_provider import _decode_day_bid_ask
    raw = struct.pack(">IIIff", 1000, 155123, 155113, 1.0, 1.0)
    base = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    ticks = _decode_day_bid_ask(lzma.compress(raw), base, point=1000, symbol="USDJPY")
    assert ticks[0]["bid"] == 155.113
    assert ticks[0]["ask"] == 155.123


def test_bid_ask_iterator_records_archive_retrieval_provenance():
    import hashlib
    from app.dukascopy_history_provider import iter_dukascopy_bid_ask_ticks
    now = int(datetime(2026, 1, 3, 0, 0, 3, tzinfo=timezone.utc).timestamp() * 1000)
    payload = lzma.compress(struct.pack(">IIIff", 1000, 108010, 108000, 1.0, 1.0))
    class Response:
        status_code = 200
        content = payload
        headers = {"ETag": '"abc123"', "Last-Modified": "Sat, 03 Jan 2026 00:00:00 GMT"}
        def raise_for_status(self): return None
    class Client:
        def get(self, *args, **kwargs): return Response()
    ticks = list(iter_dukascopy_bid_ask_ticks(
        symbols=("EURUSD",), days=1, now_ms=now, client=Client()))
    tick = ticks[0]
    assert tick["archive_date_utc"] == "2026-01-03"
    assert tick["archive_url"].endswith("/EURUSD/2026/00/03_ticks.bi5")
    assert tick["archive_http_status"] == 200
    assert tick["archive_retrieved_at_ms"] > 0
    assert tick["archive_payload_sha256"] == hashlib.sha256(payload).hexdigest()
    assert tick["archive_etag"] == '"abc123"'
    assert tick["archive_last_modified"] == "Sat, 03 Jan 2026 00:00:00 GMT"
    assert tick["availability_ts_ms"] is None


def test_bid_ask_decoder_rejects_malformed_record_length():
    import pytest
    from app.dukascopy_history_provider import _decode_day_bid_ask
    with pytest.raises(ValueError, match="invalid Dukascopy BI5 record length"):
        _decode_day_bid_ask(lzma.compress(b"not-a-full-record"), 1767225600000)


def test_bid_ask_iterator_skips_missing_archive_day_and_continues():
    from app.dukascopy_history_provider import iter_dukascopy_bid_ask_ticks
    now = int(datetime(2026, 1, 3, 0, 0, 3, tzinfo=timezone.utc).timestamp() * 1000)
    payload = lzma.compress(struct.pack(">IIIff", 1000, 108010, 108000, 1.0, 1.0))
    class Response:
        def __init__(self, status):
            self.status_code = status
            self.content = payload if status == 200 else b""
            self.headers = {}
        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError("unexpected status")
    class Client:
        def __init__(self): self.days = []
        def get(self, url, **kwargs):
            self.days.append(url.rsplit("/", 1)[-1][:2])
            return Response(404 if "/00/02_" in url else 200)
    client = Client()
    ticks = list(iter_dukascopy_bid_ask_ticks(
        symbols=("EURUSD",), days=2, now_ms=now, client=client))
    assert len(client.days) == 2
    assert len(ticks) == 1
    assert ticks[0]["archive_date_utc"] == "2026-01-03"


def test_bid_ask_iterator_fails_closed_on_network_gap():
    import pytest
    import httpx
    from app.dukascopy_history_provider import iter_dukascopy_bid_ask_ticks
    now = int(datetime(2026, 1, 3, 0, 0, 3, tzinfo=timezone.utc).timestamp() * 1000)
    class BrokenClient:
        def get(self, *args, **kwargs):
            raise httpx.TimeoutException("simulated archive timeout")
    with pytest.raises(RuntimeError, match="DUKASCOPY_ARCHIVE_DAY_FETCH_FAILED"):
        list(iter_dukascopy_bid_ask_ticks(
            symbols=("EURUSD",), days=1, now_ms=now, client=BrokenClient()))


def test_archive_day_iterator_preserves_missing_and_downloaded_day_ledger():
    from app.dukascopy_history_provider import iter_dukascopy_archive_days
    now = int(datetime(2026, 1, 3, 0, 0, 3, tzinfo=timezone.utc).timestamp() * 1000)
    payload = lzma.compress(struct.pack(">IIIff", 1000, 108010, 108000, 1.0, 1.0))
    class Response:
        def __init__(self, status):
            self.status_code = status
            self.content = payload if status == 200 else b""
            self.headers = {"ETag": "etag-1"}
        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError("unexpected status")
    class Client:
        def get(self, url, **kwargs):
            return Response(404 if "/00/02_" in url else 200)
    rows = list(iter_dukascopy_archive_days(
        symbols=("EURUSD",), days=2, now_ms=now, client=Client()))
    assert [row["archive_status"] for row in rows] == ["NOT_FOUND", "DOWNLOADED"]
    assert rows[0]["payload_sha256"] is None
    assert rows[0]["ticks"] == []
    assert len(rows[1]["ticks"]) == 1
    assert rows[1]["retrieved_at_ms"] > 0
    assert len(rows[1]["payload_sha256"]) == 64
    assert rows[1]["etag"] == "etag-1"


def test_archive_day_iterator_records_empty_successful_archive():
    from app.dukascopy_history_provider import iter_dukascopy_archive_days
    now = int(datetime(2026, 1, 3, 0, 0, 3, tzinfo=timezone.utc).timestamp() * 1000)
    class Response:
        status_code = 200
        content = b""
        headers = {}
        def raise_for_status(self): return None
    class Client:
        def get(self, *args, **kwargs): return Response()
    rows = list(iter_dukascopy_archive_days(
        symbols=("EURUSD",), days=1, now_ms=now, client=Client()))
    assert len(rows) == 1
    assert rows[0]["archive_status"] == "EMPTY"
    assert rows[0]["ticks"] == []
    assert rows[0]["payload_sha256"] is not None
