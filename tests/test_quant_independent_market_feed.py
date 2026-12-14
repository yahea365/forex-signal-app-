from __future__ import annotations

from datetime import datetime, timezone
import time

from app.quant_lab import market_bridge


class Response:
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        return None
    def json(self):
        return self.payload


class DirectBiQuoteClient:
    def __init__(self, *args, **kwargs):
        pass
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def get(self, url, params=None, headers=None, **kwargs):
        now = int(time.time() * 1000)
        if url.endswith("/api/USDJPY"):
            return Response({"symbol": "USDJPY", "timestamp": datetime.now(timezone.utc).isoformat(),
                             "bid": 155.213, "ask": 155.223, "source": "direct-test",
                             "marketState": "open", "stale": False, "quoteAgeSeconds": 0})
        if url.endswith("/api/DXY"):
            return Response({"timestamp": datetime.now(timezone.utc).isoformat(),
                             "mid": 104.5, "source": "test", "marketState": "open",
                             "stale": False})
        if url.endswith("/api/DXY/ohlc"):
            interval_ms = 3_600_000
        elif url.endswith("/ohlc"):
            interval_ms = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000,
                           "4h": 14_400_000, "1d": 86_400_000}[params["interval"]]
        else:
            return Response({"timestamp": datetime.now(timezone.utc).isoformat(),
                             "bid": 1.1, "ask": 1.1001, "source": "direct-test",
                             "marketState": "open", "stale": False})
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
        return Response({"bars": bars})


def test_independent_feed_needs_no_elia_trade_secret_or_url(tmp_path, monkeypatch):
    monkeypatch.delenv("ELIA_TRADE_READONLY_BASE_URL", raising=False)
    monkeypatch.delenv("ELIA_QUANT_READONLY_TOKEN", raising=False)
    monkeypatch.setenv("ELIA_QUANT_DXY_HISTORY_CACHE", str(tmp_path / "dxy.json"))
    monkeypatch.setenv("ELIA_QUANT_FX_HISTORY_CACHE", str(tmp_path / "fx.json"))
    monkeypatch.setattr(market_bridge.httpx, "Client", DirectBiQuoteClient)

    class Calendar:
        def fetch(self, now_ms=None):
            return {"status": "available", "source": "BiQuote calendar",
                    "coverage_complete": True, "truncated": False,
                    "events": [{"currency": "USD", "impact": "low",
                                "event_at_ms": now_ms + 3_600_000, "name": "test"}]}

    monkeypatch.setattr(market_bridge, "_biquote_calendar_client", Calendar())
    monkeypatch.setattr(market_bridge, "M15_HISTORY_PATH", tmp_path / "m15-cache.json")
    monkeypatch.setattr(market_bridge, "_m15_history_cache", None)
    monkeypatch.setattr(market_bridge, "M5_HISTORY_PATH", tmp_path / "m5-cache.json")
    monkeypatch.setattr(market_bridge, "_m5_history_cache", None)

    result = market_bridge.build_readonly_snapshot()
    assert result["state"] == "READY"
    assert result["report"]["elia_trade_dependency"] is False
    assert result["report"]["fresh_quotes"] == len(market_bridge.SYMBOLS)
    assert result["report"]["ready_timeframes"] == len(market_bridge.PRIMARY_FX_SYMBOLS) * len(market_bridge.TIMEFRAMES)
    assert result["snapshot"]["quotes"]["EURUSD"]["source"] == "BiQuote:direct-test"
    assert result["snapshot"]["quotes"]["USDJPY"]["source"].startswith("BiQuote:")
    assert result["snapshot"]["bars"]["EURUSD"]["M5"]
