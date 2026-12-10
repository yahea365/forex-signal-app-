from app.quant_lab.economic_impact import evaluate_economic_event_impact


def _snapshot():
    start = 1_100_000_000_000
    bars = []
    for i in range(80):
        # Mild upward movement; only closed, timestamped M5 candles.
        close = 1.1000 + i * 0.00001
        bars.append({"ts": start + i * 300_000, "open": close - .00001,
                     "high": close + .00002, "low": close - .00002,
                     "close": close, "complete": True})
    events = []
    for i in range(6):
        events.append({
            "name": "US CPI", "series_code": "US_CPI", "currency": "USD",
            "impact": "high", "event_at_ms": start + (20 + i * 8) * 300_000,
            "actual": 3.2 + i * .1, "forecast": 3.0,
        })
    return {"now_ms": start + 80 * 300_000,
            "news": {"events": events},
            "bars": {"EURUSD": {"M5": bars}, "GBPUSD": {"M5": bars}}}


def test_event_study_and_surprise_regression_are_research_only():
    result = evaluate_economic_event_impact(_snapshot())
    assert result["state"] == "RESEARCH_ONLY"
    assert result["resolved_events"] == 6
    assert result["pairs"]["EURUSD"]["state"] == "AVAILABLE"
    indicator = result["pairs"]["EURUSD"]["indicators"][0]
    assert indicator["currency"] == "USD"
    assert indicator["event_study"]["15"]["n"] > 0
    assert indicator["surprise_regression"]["15"]["state"] == "DESCRIPTIVE_ONLY"
    assert result["can_block_or_modify_signals"] is False
    assert result["execution_enabled"] is False


def test_upcoming_or_unresolved_events_are_pending_not_fabricated():
    snapshot = _snapshot()
    snapshot["news"]["events"] = [{
        "name": "ECB Rate Decision", "currency": "EUR",
        "event_at_ms": snapshot["now_ms"] + 3_600_000,
        "actual": None, "forecast": 2.5,
    }]
    result = evaluate_economic_event_impact(snapshot)
    assert result["pending_events"] == 1
    assert result["resolved_events"] == 0
    assert result["pairs"]["EURUSD"]["state"] == "INSUFFICIENT_HISTORY"
