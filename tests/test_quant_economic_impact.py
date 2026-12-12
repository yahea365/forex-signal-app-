from app.quant_lab.economic_impact import evaluate_economic_event_impact


def test_event_study_uses_closed_bars_and_never_gates_signals():
    event_ms = 1_700_000_000_000
    bars = []
    for i in range(-6, 40):
        bars.append({
            "ts": event_ms + i * 5 * 60_000,
            "open": 1.1, "high": 1.11, "low": 1.09,
            "close": 1.1 + i * 0.0001, "complete": True,
        })
    result = evaluate_economic_event_impact({
        "now_ms": event_ms + 4_000_000,
        "news": {"events": [{
            "name": "US CPI", "currency": "USD",
            "event_at_ms": event_ms, "actual": 3.2,
            "forecast": 3.0, "series_code": "US_CPI",
        }]},
        "bars": {"EURUSD": {"M5": bars}, "GBPUSD": {"M5": bars}},
    })
    assert result["state"] == "RESEARCH_ONLY"
    assert result["events_evaluated"] == 1
    assert "EURUSD" in result["results"][0]["currency_returns_bps"]
    assert result["can_block_or_modify_signals"] is False
    assert result["execution_enabled"] is False


def test_future_or_unresolved_event_is_pending_not_fabricated():
    result = evaluate_economic_event_impact({
        "now_ms": 1_700_000_000_000,
        "news": {"events": [{
            "name": "ECB Rate Decision", "currency": "EUR",
            "event_at_ms": 1_700_100_000_000,
            "actual": None, "forecast": 4.0,
        }]},
        "bars": {},
    })
    assert result["events_evaluated"] == 0
    assert result["events_pending_or_unresolved"] == 1
    assert result["results"] == []



def test_usdjpy_event_impact_uses_usd_base_and_jpy_quote_signs():
    event_ms = 1_700_000_000_000
    bars = []
    for i in range(-6, 40):
        close = 155.0 + i * 0.01
        bars.append({
            "ts": event_ms + i * 5 * 60_000,
            "open": close - 0.005, "high": close + 0.01,
            "low": close - 0.01, "close": close, "complete": True,
        })
    result = evaluate_economic_event_impact({
        "now_ms": event_ms + 4_000_000,
        "news": {"events": [{
            "name": "BoJ decision", "currency": "JPY",
            "event_at_ms": event_ms, "actual": 0.25,
            "forecast": 0.10, "series_code": "JP_POLICY",
        }]},
        "bars": {"USDJPY": {"M5": bars}},
    })
    assert result["events_evaluated"] == 1
    signed = result["results"][0]["currency_returns_bps"]["USDJPY"]["15m"]
    assert signed < 0
    assert result["execution_enabled"] is False
