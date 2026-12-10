from __future__ import annotations

from datetime import datetime, timezone
import time

from app.quant_lab import market_bridge


class FakeResponse:
    status_code = 200
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        return None
    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.calls = []
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def get(self, url, params=None, headers=None):
        self.calls.append(("GET", url, params))
        now = int(time.time() * 1000)
        if url.endswith("/api/candles"):
            tf = params["timeframe"]
            duration = market_bridge.FRAME_MS[tf]
            bars = [{"ts": now - (10-i)*duration - duration,
                     "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1005}
                    for i in range(10)]
            return FakeResponse({"valid": True, "candles": bars, "source": "ELIA TRADE"})
        if "biquote.io/api/" in url:
            return FakeResponse({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "bid": 1.1, "ask": 1.1001, "source": "test-provider",
                "marketState": "open", "stale": False,
            })
        if url.endswith("/api/market-context"):
            return FakeResponse({
                "dxy": {"status": "valid", "trend": "BUY", "ts": now,
                        "source": "BiQuote DXY"},
                "forex_calendar": {"status": "available", "events": [],
                                   "coverage_complete": True,
                                   "source": "BiQuote Economic Calendar"},
            })
        raise AssertionError(f"Unexpected URL: {url}")


def test_readonly_bridge_builds_two_pair_multiframe_snapshot(monkeypatch):
    monkeypatch.setenv("ELIA_TRADE_READONLY_BASE_URL",
                       "https://elia-trade-production.example")
    monkeypatch.setenv("ELIA_QUANT_READONLY_TOKEN", "test-readonly-token")
    monkeypatch.setattr(market_bridge.httpx, "Client", FakeClient)
    result = market_bridge.build_readonly_snapshot()
    assert result["state"] == "READY"
    assert result["report"]["read_only"] is True
    assert result["report"]["write_requests"] == 0
    assert result["report"]["ready_timeframes"] == 10
    assert result["report"]["fresh_quotes"] == 2
    assert set(result["snapshot"]["bars"]) == {"EURUSD", "GBPUSD"}
    assert result["snapshot"]["quotes"]["EURUSD"]["source"].startswith("BiQuote:")
    assert result["snapshot"]["dxy"]["trend"] == "BUY"
    assert result["snapshot"]["news"]["coverage_complete"] is True


def test_bridge_requires_https_source(monkeypatch):
    monkeypatch.setenv("ELIA_TRADE_READONLY_BASE_URL",
                       "http://not-secure.example")
    monkeypatch.setenv("ELIA_QUANT_READONLY_TOKEN", "test-readonly-token")
    result = market_bridge.build_readonly_snapshot()
    assert result["state"] == "INVALID_CONFIGURATION"
