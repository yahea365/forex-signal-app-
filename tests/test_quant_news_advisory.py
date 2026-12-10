import time

from app import elia_v3_adapter


def test_recent_unconfirmed_high_impact_news_does_not_clear_quant_signals(monkeypatch):
    now = int(time.time() * 1000)
    monkeypatch.setattr(elia_v3_adapter, "validate_dxy_context",
                        lambda dxy, now_ms: (False, "DXY unavailable"))
    monkeypatch.setattr(elia_v3_adapter, "evaluate_news_context",
                        lambda news, symbol, now_ms: (False, "calendar incomplete", {"status": "unknown"}))
    monkeypatch.setattr(elia_v3_adapter, "_bars", lambda snapshot, symbol, tf, now_ms: [])
    monkeypatch.setattr(
        elia_v3_adapter, "analyze",
        lambda market: {
            "market_status": "SIGNALS",
            "signals": [{"engine": "SCALP", "direction": "BUY", "entry": 1.1}],
            "engine_diagnostics": {},
            "predictive_brain": {"state": "MIXED"},
        },
    )
    monkeypatch.setattr(elia_v3_adapter, "analyze_multitimeframe_forward_math",
                        lambda *args: {"state": "RESEARCH_ONLY"})
    monkeypatch.setattr(
        elia_v3_adapter, "build_news_signal_context",
        lambda news, symbol, bars, now_ms: {
            "state": "AVAILABLE",
            "events": [{
                "name": "High impact event", "impact": "high",
                "event_at_ms": now_ms - 60_000,
                "pair_bias": "positive",
                "actual_forecast_available": False,
                "reaction": {"status": "unavailable"},
            }],
        },
    )
    monkeypatch.setattr(elia_v3_adapter, "enrich_fx_moe",
                        lambda market, result, snapshot, context: {"signals_added": 0})
    monkeypatch.setattr(elia_v3_adapter, "attach_eight_core",
                        lambda *args: {"core_count": 8, "execution_enabled": False})

    snapshot = {
        "quotes": {
            "EURUSD": {"bid": 1.1, "ask": 1.1001, "ts": now, "source": "test"},
            "GBPUSD": {"bid": 1.25, "ask": 1.2501, "ts": now, "source": "test"},
        },
        "bars": {}, "dxy": {}, "news": {"events": []},
    }
    result = elia_v3_adapter.run_v3(snapshot)

    for symbol in ("EURUSD", "GBPUSD"):
        item = result["symbols"][symbol]
        assert item["signals"], "unconfirmed news must remain advisory, not erase signals"
        assert item["context"]["news_policy"] == "ADVISORY_ONLY_NO_BLACKOUT"
        assert item["context"]["post_release_confirmation_required"] is False
        assert item["signals"][0]["fundamental_context"]["recent_high_impact_release"] is True
