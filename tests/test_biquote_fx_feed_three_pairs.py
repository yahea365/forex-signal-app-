from datetime import datetime, timezone
import time

import pytest

from biquote_fx_feed import BiQuoteFxFeed, FRAMES


class Response:
    status_code = 200
    def __init__(self, data):
        self.data = data
    def json(self):
        return self.data


class FakeHttp:
    def __init__(self, now_ms, *, short_usdjpy_d1=False):
        self.now_ms = now_ms
        self.short_usdjpy_d1 = short_usdjpy_d1
        self.closed = False
    def get(self, url, params=None, headers=None, timeout=None):
        if url.endswith("/api/EURUSD") or url.endswith("/api/GBPUSD") or url.endswith("/api/USDJPY"):
            symbol = url.rsplit("/", 1)[-1]
            price = {"EURUSD": 1.1, "GBPUSD": 1.27, "USDJPY": 155.0}[symbol]
            pip = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}[symbol]
            spread = {"EURUSD": 0.00006, "GBPUSD": 0.00010, "USDJPY": 0.019}[symbol]
            stamp = datetime.fromtimestamp(self.now_ms / 1000, tz=timezone.utc).isoformat()
            return Response({
                "timestamp": stamp, "lastQuoteAt": stamp,
                "bid": price, "ask": price + spread,
                "source": "fixture", "marketState": "open",
                "stale": False, "quoteAgeSeconds": 0,
            })
        symbol = url.split("/api/")[1].split("/")[0]
        interval = (params or {}).get("interval")
        timeframe = next((tf for tf, (value, _) in FRAMES.items() if value == interval), None)
        assert timeframe is not None
        duration = FRAMES[timeframe][1]
        count = 59 if self.short_usdjpy_d1 and symbol == "USDJPY" and timeframe == "D1" else 60
        base = {"EURUSD": 1.1, "GBPUSD": 1.27, "USDJPY": 155.0}[symbol]
        pip = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}[symbol]
        bars = []
        start = self.now_ms - (count + 2) * duration
        for index in range(count):
            stamp = start + index * duration
            op = base + index * pip * 0.01
            cl = op + pip * 0.02
            bars.append({
                "openTime": datetime.fromtimestamp(stamp / 1000, tz=timezone.utc).isoformat(),
                "open": op, "high": cl + pip * 0.1,
                "low": op - pip * 0.1, "close": cl, "isOpen": False,
            })
        return Response({"bars": bars})
    def close(self):
        self.closed = True


def test_biquote_feed_polls_three_pairs_with_verified_pip_conventions():
    now = int(time.time() * 1000)
    received = {}
    feed = BiQuoteFxFeed(lambda symbol, quote: received.update({symbol: quote}),
                         lambda candles: None, http_client=FakeHttp(now))
    feed.refresh_quotes(now)
    assert set(received) == {"EURUSD", "GBPUSD", "USDJPY"}
    assert received["USDJPY"]["pip_size"] == 0.01
    assert received["USDJPY"]["spread_pips"] == 1.9
    assert received["EURUSD"]["pip_size"] == 0.0001


def test_usdjpy_d1_gap_does_not_discard_other_real_candle_series():
    now = int(time.time() * 1000)
    received = {}
    feed = BiQuoteFxFeed(lambda symbol, quote: None,
                         lambda candles: received.update(candles),
                         http_client=FakeHttp(now, short_usdjpy_d1=True))
    result = feed.refresh_candles(now)
    assert set(result) == {"EURUSD", "GBPUSD", "USDJPY"}
    assert set(result["USDJPY"]) == {"M5", "M15", "H1", "H4"}
    assert len(result["USDJPY"]["H4"]) == 60
    assert "USDJPY_D1:ValueError" in feed.status()["last_warnings"]
    assert received["EURUSD"]["D1"]
    assert received["USDJPY"]["H4"]


def test_biquote_feed_rejects_unverified_symbol_subset():
    with pytest.raises(ValueError):
        BiQuoteFxFeed(lambda *args: None, lambda *args: None,
                      http_client=FakeHttp(int(time.time() * 1000)),
                      symbols=("XAUUSD",))
