from datetime import datetime, timezone

from biquote_fx_feed import BiQuoteFxFeed


class FakeResponse:
    status_code = 200
    def __init__(self, payload): self.payload = payload
    def json(self): return self.payload


class FakeHttp:
    def __init__(self, now_ms):
        self.now_ms = now_ms
        self.calls = []
    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params))
        if url.endswith("/api/USDJPY"):
            return FakeResponse({
                "timestamp": datetime.fromtimestamp(self.now_ms / 1000, timezone.utc).isoformat(),
                "bid": 150.122, "ask": 150.124, "source": "Broker 1",
                "marketState": "open", "stale": False, "quoteAgeSeconds": 0,
            })
        if url.endswith("/api/USDJPY/ohlc"):
            interval = params["interval"]
            durations = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000,
                         "4h": 14_400_000, "1d": 86_400_000}
            duration = durations[interval]
            bars = []
            for index in range(70):
                ts = self.now_ms - (70 - index) * duration
                bars.append({
                    "openTime": datetime.fromtimestamp(ts / 1000, timezone.utc).isoformat(),
                    "open": 150.100, "high": 150.150, "low": 150.050,
                    "close": 150.120, "isOpen": False,
                })
            return FakeResponse({"bars": bars})
        raise AssertionError("Unexpected BiQuote endpoint: " + url)


def test_usdjpy_quote_uses_one_hundredth_pip():
    now_ms = 1_800_000_000_000
    quotes = []
    http = FakeHttp(now_ms)
    feed = BiQuoteFxFeed(
        on_quote=lambda symbol, quote: quotes.append((symbol, quote)),
        on_candles=lambda candles: None,
        http_client=http,
        symbols=("USDJPY",),
    )
    feed.refresh_quotes(now_ms=now_ms)
    assert len(quotes) == 1
    assert quotes[0][0] == "USDJPY"
    assert quotes[0][1]["spread_pips"] == 0.2
    assert all("/api/USDJPY" in url for url, _ in http.calls)


def test_usdjpy_closed_candles_are_fetched_without_eu_gu_overwrite():
    now_ms = 1_800_000_000_000
    received = []
    http = FakeHttp(now_ms)
    feed = BiQuoteFxFeed(
        on_quote=lambda symbol, quote: None,
        on_candles=lambda candles: received.append(candles),
        http_client=http,
        symbols=("USDJPY",),
    )
    result = feed.refresh_candles(now_ms=now_ms)
    assert list(result) == ["USDJPY"]
    assert set(result["USDJPY"]) == {"M5", "M15", "H1", "H4", "D1"}
    assert all(len(rows) == 70 for rows in result["USDJPY"].values())
    assert received[0] == result
    assert all("/api/USDJPY/ohlc" in url for url, _ in http.calls)
