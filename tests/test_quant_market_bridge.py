from __future__ import annotations

from datetime import datetime, timezone
import time

import httpx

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
    def get(self, url, params=None, headers=None, **kwargs):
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
        if "biquote.io/api/" in url and url.endswith("/ohlc"):
            interval_ms = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000,
                           "4h": 14_400_000, "1d": 86_400_000}[params["interval"]]
            bars = []
            for i in range(80):
                is_jpy = "/api/USDJPY/" in url
                close = (155.0 + i * 0.001) if is_jpy else (1.1 + i * 0.00001)
                delta = 0.005 if is_jpy else 0.0001
                bars.append({
                    "openTime": datetime.fromtimestamp(
                        (now - (80-i)*interval_ms) / 1000, timezone.utc).isoformat(),
                    "open": close - delta*0.2, "high": close + delta,
                    "low": close - delta, "close": close, "isOpen": False,
                })
            return FakeResponse({"bars": bars})
        if url.endswith("/api/USDJPY"):
            return FakeResponse({
                "symbol": "USDJPY", "timestamp": datetime.now(timezone.utc).isoformat(),
                "bid": 155.213, "ask": 155.223, "source": "test-jpy-provider",
                "marketState": "open", "stale": False, "quoteAgeSeconds": 0,
            })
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


def test_readonly_bridge_builds_three_pair_multiframe_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("ELIA_QUANT_DXY_HISTORY_CACHE", str(tmp_path / "dxy.json"))
    monkeypatch.setenv("ELIA_QUANT_FX_HISTORY_CACHE", str(tmp_path / "fx.json"))
    monkeypatch.setattr(market_bridge.httpx, "Client", FakeClient)
    class FakeCalendar:
        def fetch(self, now_ms=None):
            return {"status": "available", "source": "BiQuote Economic Calendar",
                    "coverage_complete": True, "truncated": False,
                    "events": [{"currency": "USD", "impact": "low",
                                "event_at_ms": now_ms + 3_600_000, "name": "test event"}]}
    monkeypatch.setattr(market_bridge, "_biquote_calendar_client", FakeCalendar())
    monkeypatch.setattr(dukascopy_history_provider, "fetch_dukascopy_m15",
                        lambda **kwargs: (_ for _ in ()).throw(AssertionError("history refresh must be off-path")))
    monkeypatch.setattr(dukascopy_history_provider, "fetch_dukascopy_m5",
                        lambda **kwargs: (_ for _ in ()).throw(AssertionError("M5 refresh must be off-path")))
    monkeypatch.setattr(market_bridge, "M15_HISTORY_PATH", tmp_path / "m15-cache.json")
    monkeypatch.setattr(market_bridge, "_m15_history_cache", None)
    monkeypatch.setattr(market_bridge, "M5_HISTORY_PATH", tmp_path / "m5-cache.json")
    monkeypatch.setattr(market_bridge, "_m5_history_cache", None)
    result = market_bridge.build_readonly_snapshot()
    assert result["state"] == "READY"
    assert result["report"]["read_only"] is True
    assert result["report"]["write_requests"] == 0
    assert result["report"]["ready_timeframes"] == 15
    assert result["report"]["total_timeframes"] == 15
    assert result["report"]["optional_timeframes"] == []
    assert result["report"]["active_symbols"] == ["EURUSD", "GBPUSD", "USDJPY"]
    for symbol in market_bridge.SYMBOLS:
        assert result["report"]["candles"][symbol]["M5"]["state"] == "READY"
        assert len(result["snapshot"]["bars"][symbol]["M5"]) == 80
    assert result["report"]["predictive_history"]["symbols"]["USDJPY"]["bars"] == 80
    assert result["report"]["fresh_quotes"] == 3
    assert result["report"]["quote_ready_symbols"] == ["EURUSD", "GBPUSD", "USDJPY"]
    assert result["snapshot"]["quotes"]["USDJPY"]["bid"] == 155.213
    assert result["snapshot"]["quotes"]["USDJPY"]["ask"] == 155.223
    assert result["snapshot"]["quotes"]["USDJPY"]["source"].startswith("BiQuote:")
    assert set(result["snapshot"]["bars"]) == {"EURUSD", "GBPUSD", "USDJPY"}
    assert result["snapshot"]["quotes"]["EURUSD"]["source"].startswith("BiQuote:")
    assert result["snapshot"]["dxy"]["trend"] == "BUY"
    assert result["snapshot"]["news"]["coverage_complete"] is True


def test_predictive_history_supplements_provider_m15_and_caches(tmp_path, monkeypatch):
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
    assert calls[0][0] == 10
    assert (tmp_path / "m15.json").is_file()

    second = market_bridge._refresh_predictive_m15_history(snapshot, now + 60_000)
    assert second["cache_refreshed"] is False
    assert len(calls) == 1



def test_usdjpy_m5_history_uses_real_provider_and_caches(tmp_path, monkeypatch):
    now = (int(time.time() * 1000) // market_bridge.FRAME_MS["M5"]) * market_bridge.FRAME_MS["M5"]
    rows = [
        {"ts": now - (60-i) * market_bridge.FRAME_MS["M5"],
         "open": 1.1000 + i * .00001, "high": 1.1002 + i * .00001,
         "low": 1.0998 + i * .00001, "close": 1.1001 + i * .00001,
         "complete": True}
        for i in range(60)
    ]
    calls = []
    def fake_history(*, days, symbols, now_ms):
        calls.append((days, symbols, now_ms))
        return {symbol: rows for symbol in symbols}
    monkeypatch.setattr(dukascopy_history_provider, "fetch_dukascopy_m5", fake_history)
    monkeypatch.setattr(market_bridge, "M5_HISTORY_PATH", tmp_path / "m5.json")
    monkeypatch.setattr(market_bridge, "_m5_history_cache", None)
    snapshot = {"bars": {symbol: {"M5": []} for symbol in market_bridge.SYMBOLS}}

    first = market_bridge._refresh_m5_history(snapshot, now)
    assert first["state"] == "PARTIAL"
    assert first["symbols"]["USDJPY"]["state"] == "READY"
    assert first["symbols"]["USDJPY"]["bars"] == 60
    assert len(snapshot["bars"]["USDJPY"]["M5"]) == 60
    assert first["symbols"]["EURUSD"]["state"] == "UNAVAILABLE"
    assert first["symbols"]["GBPUSD"]["state"] == "UNAVAILABLE"
    assert calls[0][0:2] == (1, ("USDJPY",))
    assert (tmp_path / "m5.json").is_file()

    second = market_bridge._refresh_m5_history(snapshot, now + 60_000)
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


def test_dxy_h1_accepts_numeric_provider_timestamps(tmp_path, monkeypatch):
    monkeypatch.setenv("ELIA_QUANT_DXY_HISTORY_CACHE", str(tmp_path / "dxy.json"))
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


def test_dxy_h1_history_survives_market_closure_and_provider_outage(tmp_path, monkeypatch):
    now = int(time.time() * 1000)
    cache_path = tmp_path / "dxy-h1.json"
    monkeypatch.setenv("ELIA_QUANT_DXY_HISTORY_CACHE", str(cache_path))

    bars = []
    for i in range(80):
        close = 104.0 + i * 0.01
        bars.append({
            "ts": now - (80-i) * 3_600_000,
            "open": close - 0.005, "high": close + 0.01,
            "low": close - 0.01, "close": close,
        })

    class ClosedMarketClient:
        def get(self, url, params=None, headers=None):
            if url.endswith("/api/DXY/ohlc"):
                return FakeResponse({"bars": bars})
            if url.endswith("/api/DXY"):
                return FakeResponse({
                    "timestamp": now - 86_400_000, "mid": 104.0,
                    "source": "closed-test", "marketState": "closed", "stale": True,
                })
            raise AssertionError(url)

    first = market_bridge._fetch_biquote_dxy(ClosedMarketClient(), now)
    assert first["status"] == "HISTORY_ONLY"
    assert first["history_only"] is True
    assert len(first["bars"]) == 80
    assert first["value"] == bars[-1]["close"]
    assert cache_path.is_file()

    class OfflineClient:
        def get(self, url, params=None, headers=None):
            raise httpx.ConnectError("provider offline")

    second = market_bridge._fetch_biquote_dxy(OfflineClient(), now + 60_000)
    assert second["status"] == "HISTORY_ONLY"
    assert len(second["bars"]) == 80
    assert second["value"] == bars[-1]["close"]


def test_all_active_fx_closed_candles_are_persisted_for_holidays(tmp_path, monkeypatch):
    now = int(time.time() * 1000)
    cache_path = tmp_path / "fx-history.json"
    monkeypatch.setenv("ELIA_QUANT_FX_HISTORY_CACHE", str(cache_path))
    rows = [{
        "ts": now - (30-i) * market_bridge.FRAME_MS["H1"],
        "open": 1.10 + i * 0.0001, "high": 1.101 + i * 0.0001,
        "low": 1.099 + i * 0.0001, "close": 1.1005 + i * 0.0001,
        "complete": True,
    } for i in range(30)]
    jpy_rows = [{**row, "open": row["open"] * 140, "high": row["high"] * 140,
                 "low": row["low"] * 140, "close": row["close"] * 140}
                for row in rows]
    first = {"bars": {"EURUSD": {"H1": rows}, "GBPUSD": {"H1": rows},
                      "USDJPY": {"H1": jpy_rows}}}
    first_report = {"candles": {}}
    market_bridge._merge_persisted_pair_candles(first, first_report, now)
    assert cache_path.is_file()
    assert len(first["bars"]["EURUSD"]["H1"]) == 30
    assert first_report["candles"]["GBPUSD"]["H1"]["state"] == "READY"
    assert len(first["bars"]["USDJPY"]["H1"]) == 30
    assert first_report["candles"]["USDJPY"]["H1"]["state"] == "READY"

    holiday_snapshot = {"bars": {symbol: {"H1": []} for symbol in market_bridge.ACTIVE_FX_SYMBOLS}}
    holiday_report = {"candles": {}}
    market_bridge._merge_persisted_pair_candles(holiday_snapshot, holiday_report, now + 60_000)
    assert len(holiday_snapshot["bars"]["EURUSD"]["H1"]) == 30
    assert len(holiday_snapshot["bars"]["GBPUSD"]["H1"]) == 30
    assert len(holiday_snapshot["bars"]["USDJPY"]["H1"]) == 30
    assert holiday_report["candles"]["EURUSD"]["H1"]["count"] == 30



def test_bridge_does_not_require_elia_trade_url_or_token(tmp_path, monkeypatch):
    monkeypatch.delenv("ELIA_TRADE_READONLY_BASE_URL", raising=False)
    monkeypatch.delenv("ELIA_QUANT_READONLY_TOKEN", raising=False)
    monkeypatch.setenv("ELIA_QUANT_DXY_HISTORY_CACHE", str(tmp_path / "dxy.json"))
    monkeypatch.setattr(market_bridge.httpx, "Client", FakeClient)
    class FakeCalendar:
        def fetch(self, now_ms=None):
            return {"status": "available", "source": "BiQuote Economic Calendar",
                    "coverage_complete": True, "truncated": False, "events": []}
    monkeypatch.setattr(market_bridge, "_biquote_calendar_client", FakeCalendar())
    monkeypatch.setattr(market_bridge, "_refresh_predictive_m15_history",
                        lambda snapshot, now_ms, **kwargs: {"symbols": {}, "cache_refreshed": False})
    monkeypatch.setattr(market_bridge, "_refresh_m5_history",
                        lambda snapshot, now_ms, **kwargs: {"symbols": {}, "state": "PARTIAL"})
    monkeypatch.setattr(dukascopy_history_provider, "fetch_dukascopy_latest_quote", lambda **kwargs: None)
    result = market_bridge.build_readonly_snapshot()
    assert result["report"]["elia_trade_dependency"] is False
    assert result["report"]["fresh_quotes"] == len(market_bridge.SYMBOLS)
    assert result["report"]["ready_timeframes"] == len(market_bridge.ACTIVE_FX_SYMBOLS) * len(market_bridge.TIMEFRAMES)
    assert result["snapshot"]["quotes"]["EURUSD"]["source"].startswith("BiQuote:")
    assert result["snapshot"]["quotes"]["USDJPY"]["source"].startswith("BiQuote:")
