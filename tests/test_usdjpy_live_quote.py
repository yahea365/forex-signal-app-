from __future__ import annotations

import time

from app import dukascopy_history_provider
from app.quant_lab import market_bridge


def test_usdjpy_quote_is_added_to_readonly_snapshot(monkeypatch):
    monkeypatch.setattr(market_bridge, "_biquote_calendar_client", type("Calendar", (), {
        "fetch": lambda self, now_ms=None: {"status": "available", "source": "test-calendar",
            "coverage_complete": True, "truncated": False, "events": []}
    })())
    monkeypatch.setattr(market_bridge, "_refresh_predictive_m15_history",
                        lambda snapshot, now_ms, **kwargs: {"symbols": {}, "cache_refreshed": False})
    monkeypatch.setattr(market_bridge, "_refresh_m5_history",
                        lambda snapshot, now_ms, **kwargs: {"symbols": {}, "state": "PARTIAL"})
    monkeypatch.setattr(market_bridge, "_merge_persisted_pair_candles",
                        lambda snapshot, report, now_ms: {})
    monkeypatch.setattr(market_bridge, "_revalidate_snapshot_quotes",
                        lambda snapshot, report, now_ms: len(snapshot.get("quotes", {})))
    monkeypatch.setattr(dukascopy_history_provider, "fetch_dukascopy_latest_quote",
                        lambda **kwargs: {"symbol": "USDJPY", "bid": 155.213, "ask": 155.223,
                            "ts": int(time.time() * 1000), "source": "Dukascopy real-time tick",
                            "provider": "Dukascopy", "market_state": "open", "spread_pips": 1.0})
    class NoCalendarDataClient:
        def __init__(self, *args, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, url, params=None, headers=None):
            import httpx
            raise httpx.ConnectError("test: no remote data")
    monkeypatch.setattr(market_bridge.httpx, "Client", NoCalendarDataClient)
    monkeypatch.setattr(market_bridge, "_fetch_biquote_dxy", lambda client, now_ms: {
        "status": "UNAVAILABLE", "trend": "UNKNOWN"})
    result = market_bridge.build_readonly_snapshot()
    assert result["snapshot"]["quotes"]["USDJPY"]["bid"] == 155.213
    assert result["report"]["quotes"]["USDJPY"]["state"] == "FRESH"
    assert "USDJPY" in result["report"]["quote_ready_symbols"]


def test_biquote_usdjpy_tick_is_validated_as_live_bid_ask():
    from datetime import datetime, timezone

    now = 1_800_000_000_000
    class Response:
        def raise_for_status(self): return None
        def json(self):
            return {
                "symbol": "USDJPY",
                "timestamp": datetime.fromtimestamp((now-2_000)/1000, timezone.utc).isoformat(),
                "bid": 155.213, "ask": 155.223, "source": "test-provider",
                "marketState": "open", "stale": False, "quoteAgeSeconds": 2,
            }
    class Client:
        def get(self, url, params=None, headers=None):
            assert url == "https://biquote.io/api/USDJPY"
            assert params == {"allowStale": "false"}
            return Response()

    quote = market_bridge._fetch_biquote_usdjpy_quote(Client(), now)
    assert quote["symbol"] == "USDJPY"
    assert quote["bid"] == 155.213
    assert quote["ask"] == 155.223
    assert quote["ts"] == now - 2_000
    assert quote["source"] == "BiQuote:test-provider"
    assert quote["spread_pips"] == 1.0


def test_biquote_usdjpy_tick_rejects_stale_or_mismatched_response():
    from datetime import datetime, timezone
    import pytest

    now = 1_800_000_000_000
    class Response:
        def raise_for_status(self): return None
        def json(self):
            return {
                "symbol": "USDJPY",
                "timestamp": datetime.fromtimestamp((now-45_000)/1000, timezone.utc).isoformat(),
                "bid": 155.213, "ask": 155.223, "source": "test-provider",
                "marketState": "open", "stale": False, "quoteAgeSeconds": 45,
            }
    class Client:
        def get(self, url, params=None, headers=None): return Response()

    with pytest.raises(ValueError):
        market_bridge._fetch_biquote_usdjpy_quote(Client(), now)


def test_swissquote_usdjpy_quote_uses_fresh_standard_bid_ask():
    import pytest
    now = 1_800_000_000_000
    class Response:
        def raise_for_status(self): return None
        def json(self):
            return [
                {"topo": {"platform": "MT4", "server": "Live1"},
                 "spreadProfilePrices": [
                    {"ts": now-5_000, "spreadProfile": "Premium", "bid": "155.211", "ask": "155.221"},
                    {"ts": now-5_000, "spreadProfile": "Standard", "bid": "155.210", "ask": "155.222"},
                 ]},
                {"topo": {"platform": "MT5", "server": "Live2"},
                 "spreadProfilePrices": [
                    {"ts": now-2_000, "spreadProfile": "Premium", "bid": "155.213", "ask": "155.223"},
                    {"ts": now-2_000, "spreadProfile": "Standard", "bid": "155.212", "ask": "155.224"},
                 ]},
            ]
    class Client:
        def get(self, url, headers=None):
            assert url.endswith("/USD/JPY")
            return Response()

    quote = market_bridge._fetch_swissquote_usdjpy_quote(Client(), now)
    assert quote["symbol"] == "USDJPY"
    assert quote["bid"] == 155.212
    assert quote["ask"] == 155.224
    assert quote["ts"] == now-2_000
    assert quote["source"] == "Swissquote:MT5/Live2/Standard"
    assert quote["spread_pips"] == 1.2


def test_swissquote_usdjpy_rejects_stale_timestamps():
    import pytest
    now = 1_800_000_000_000
    class Response:
        def raise_for_status(self): return None
        def json(self):
            return [{"topo": {"platform": "MT5", "server": "Live1"},
                     "spreadProfilePrices": [
                        {"ts": now-45_000, "spreadProfile": "Standard", "bid": "155.212", "ask": "155.224"}
                     ]}]
    class Client:
        def get(self, url, headers=None): return Response()

    with pytest.raises(ValueError):
        market_bridge._fetch_swissquote_usdjpy_quote(Client(), now)
