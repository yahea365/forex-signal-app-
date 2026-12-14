from test_quant_market_bridge import FakeClient
from app.quant_lab import market_bridge


class CompleteFallbackCalendar:
    def fetch(self, *, now_ms):
        return {
            "status": "available",
            "source": "BiQuote Economic Calendar",
            "checked_at": now_ms,
            "coverage_complete": True,
            "truncated": False,
            "events": [{
                "name": "US CPI", "currency": "USD", "impact": "high",
                "event_at_ms": now_ms + 3_600_000, "time_mode": "exact",
                "actual": None, "forecast": None, "previous": None,
                "source": "BiQuote calendar",
            }],
        }


def test_bridge_uses_complete_independent_calendar_when_mirror_has_no_events(monkeypatch):
    monkeypatch.setenv("ELIA_TRADE_READONLY_BASE_URL",
                       "https://elia-trade-production.example")
    monkeypatch.setenv("ELIA_QUANT_READONLY_TOKEN", "test-readonly-token")
    monkeypatch.setattr(market_bridge.httpx, "Client", FakeClient)
    monkeypatch.setattr(market_bridge, "_biquote_calendar_client",
                        CompleteFallbackCalendar(), raising=False)
    monkeypatch.setattr(market_bridge, "_refresh_predictive_m15_history",
                        lambda snapshot, now_ms, **kwargs: {"symbols": {}})

    result = market_bridge.build_readonly_snapshot()
    news = result["snapshot"]["news"]
    assert news["status"] == "available"
    assert news["source"] == "BiQuote Economic Calendar"
    assert news["fallback_used"] is True
    assert news["events"][0]["name"] == "US CPI"
    assert news["coverage_complete"] is True
    assert news["advisory_only"] is True
    assert news["full_pair_gate_clear"] is False
    assert result["report"]["context"]["news_fallback"]["used"] is True


class PartialFallbackCalendar:
    def fetch(self, *, now_ms):
        return {
            "status": "unknown",
            "source": "BiQuote Economic Calendar",
            "checked_at": now_ms,
            "coverage_complete": False,
            "truncated": False,
            "events": [{
                "name": "ECB Speaker", "currency": "EUR", "impact": "medium",
                "event_at_ms": now_ms + 86_400_000, "time_mode": "exact",
                "actual": None, "forecast": None, "previous": None,
                "source": "BiQuote calendar",
            }],
        }


def test_bridge_keeps_partial_calendar_events_visible(monkeypatch):
    monkeypatch.setenv("ELIA_TRADE_READONLY_BASE_URL",
                       "https://elia-trade-production.example")
    monkeypatch.setenv("ELIA_QUANT_READONLY_TOKEN", "test-readonly-token")
    monkeypatch.setattr(market_bridge.httpx, "Client", FakeClient)
    monkeypatch.setattr(market_bridge, "_biquote_calendar_client",
                        PartialFallbackCalendar(), raising=False)
    monkeypatch.setattr(market_bridge, "_refresh_predictive_m15_history",
                        lambda snapshot, now_ms, **kwargs: {"symbols": {}})

    result = market_bridge.build_readonly_snapshot()
    news = result["snapshot"]["news"]
    assert news["status"] == "unknown"
    assert news["events"][0]["name"] == "ECB Speaker"
    assert news["coverage_complete"] is False
    assert news["fallback_used"] is True
    assert result["report"]["context"]["news_fallback"]["used"] is True
