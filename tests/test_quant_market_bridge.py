from __future__ import annotations

from datetime import datetime, timezone
import time

from app.quant_lab import market_bridge
from app import dukascopy_history_provider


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
        if url.endswith("/api/DXY"):
            return FakeResponse({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "mid": 104.5, "dayDiffPercent": 0.25,
                "source": "test-dxy-provider", "marketState": "open", "stale": False,
            })
        if url.endswith("/api/DXY/ohlc"):
            bars = []
            for i in range(80):
                close = 103.0 + i * 0.02
                bars.append({
                    "openTime": datetime.fromtimestamp(
                        (now - (80-i)*3_600_000) / 1000, timezone.utc).isoformat(),
                    "open": close - 0.005, "high": close + 0.01,
                    "low": close - 0.01, "close": close,
                    "isOpen": False,
                })
            return FakeResponse({"symbol": "DXY", "interval": "1h", "bars": bars})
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
    assert result["report"]["ready_timeframes"] == 15
    assert result["report"]["fresh_quotes"] == 3
    assert set(result["snapshot"]["bars"]) == {"EURUSD", "GBPUSD", "USDJPY"}
    assert result["snapshot"]["quotes"]["EURUSD"]["source"].startswith("BiQuote:")
    assert result["snapshot"]["dxy"]["trend"] == "BUY"
    assert result["snapshot"]["news"]["coverage_complete"] is True


def test_bridge_requires_https_source(monkeypatch):
    monkeypatch.setenv("ELIA_TRADE_READONLY_BASE_URL",
                       "http://not-secure.example")
    monkeypatch.setenv("ELIA_QUANT_READONLY_TOKEN", "test-readonly-token")
    result = market_bridge.build_readonly_snapshot()
    assert result["state"] == "INVALID_CONFIGURATION"



def test_predictive_history_supplements_300_bar_mirror_and_caches(tmp_path, monkeypatch):
    now = int(time.time() * 1000)
    now = (now // market_bridge.FRAME_MS["M15"]) * market_bridge.FRAME_MS["M15"]
    rows = [
        {"ts": now - (600 - i) * market_bridge.FRAME_MS["M15"],
         "open": 1.1000 + i * 0.000001,
         "high": 1.1002 + i * 0.000001,
         "low": 1.0998 + i * 0.000001,
         "close": 1.1001 + i * 0.000001,
         "complete": True}
        for i in range(600)
    ]
    calls = []
    def fake_history(*, days, now_ms):
        calls.append((days, now_ms))
        return {"EURUSD": rows, "GBPUSD": rows}
    monkeypatch.setattr(dukascopy_history_provider, "fetch_dukascopy_m15", fake_history)
    monkeypatch.setattr(market_bridge, "M15_HISTORY_PATH", tmp_path / "m15.json")
    monkeypatch.setattr(market_bridge, "_m15_history_cache", None)

    snapshot = {"bars": {
        "EURUSD": {"M15": rows[-300:]},
        "GBPUSD": {"M15": rows[-300:]},
    }}
    result = market_bridge._refresh_predictive_m15_history(snapshot, now)
    assert result["symbols"]["EURUSD"]["state"] == "READY"
    assert result["symbols"]["GBPUSD"]["bars"] == 600
    assert len(snapshot["bars"]["EURUSD"]["M15"]) == 600
    assert len(calls) == 1
    assert (tmp_path / "m15.json").is_file()

    second = market_bridge._refresh_predictive_m15_history(snapshot, now + 60_000)
    assert second["cache_refreshed"] is False
    assert len(calls) == 1



def test_predictive_history_failure_is_backed_off(tmp_path, monkeypatch):
    now = int(time.time() * 1000)
    calls = []
    def unavailable(*, days, now_ms):
        calls.append(now_ms)
        return {"EURUSD": [], "GBPUSD": []}
    monkeypatch.setattr(dukascopy_history_provider, "fetch_dukascopy_m15", unavailable)
    monkeypatch.setattr(market_bridge, "M15_HISTORY_PATH", tmp_path / "m15.json")
    monkeypatch.setattr(market_bridge, "_m15_history_cache", None)
    snapshot = {"bars": {"EURUSD": {"M15": []}, "GBPUSD": {"M15": []}}}

    first = market_bridge._refresh_predictive_m15_history(snapshot, now)
    second = market_bridge._refresh_predictive_m15_history(snapshot, now + 60_000)
    assert first["refresh_error"] == "INSUFFICIENT_DUKASCOPY_HISTORY"
    assert second["cache_refreshed"] is False
    assert len(calls) == 1


def test_timestamp_accepts_iso_seconds_and_milliseconds():
    assert market_bridge._timestamp("2026-12-10T12:00:00+00:00") == 1796904000000
    assert market_bridge._timestamp(1796904000) == 1796904000000
    assert market_bridge._timestamp("1796904000000") == 1796904000000


def test_dxy_h1_accepts_numeric_provider_timestamps():
    now = int(time.time() * 1000)
    class NumericDxyClient:
        def get(self, url, params=None, headers=None):
            if url.endswith("/api/DXY"):
                return FakeResponse({
                    "timestamp": now, "mid": 105.0, "source": "numeric-test",
                    "marketState": "open", "stale": False,
                })
            bars = []
            for i in range(80):
                close = 104 + i * 0.01
                bars.append({
                    "ts": now - (80-i) * 3_600_000,
                    "open": close - .005, "high": close + .01,
                    "low": close - .01, "close": close,
                })
            return FakeResponse({"candles": bars})
    result = market_bridge._fetch_biquote_dxy(NumericDxyClient(), now)
    assert result["history_bars"] == 80
    assert len(result["bars"]) == 80
    assert result["status"] == "FRESH"


def test_dxy_last_verified_chart_survives_temporary_feed_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(market_bridge, "DXY_HISTORY_CACHE_PATH", tmp_path / "dxy.json")
    monkeypatch.setattr(market_bridge, "_dxy_history_cache", None)
    fresh = {
        "status": "FRESH", "value": 104.7, "trend": "BUY",
        "source": "BiQuote:test", "ts": 1_800_000_000_000,
        "timeframe": "H1", "history_bars": 60,
        "bars": [{"ts": 1_799_000_000_000, "open": 104.1,
                  "high": 104.2, "low": 104.0, "close": 104.15}],
    }
    assert market_bridge._dxy_with_cache(fresh)["status"] == "FRESH"
    restored = market_bridge._dxy_with_cache(error="ConnectionError")
    assert restored["status"] == "STALE"
    assert restored["is_stale"] is True
    assert restored["bars"] == fresh["bars"]
    assert restored["value"] == fresh["value"]
    assert restored["reason"] == "ConnectionError"


def test_lightweight_scalp_quote_poll_uses_only_fresh_pair_quotes(monkeypatch):
    monkeypatch.setattr(market_bridge.httpx, "Client", FakeClient)
    result = market_bridge.fetch_scalp_quotes()
    assert set(result["quotes"]) == {"EURUSD", "GBPUSD"}
    for quote in result["quotes"].values():
        assert quote["bid"] > 0
        assert quote["ask"] >= quote["bid"]
        assert quote["ts"] > 0
        assert quote["source"].startswith("BiQuote:")
    assert result["execution_enabled"] is False
