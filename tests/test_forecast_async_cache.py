from app import api_server


def test_forecast_cache_validates_only_real_outputs():
    statistical = {"symbols": {"EURUSD": {"state": "FORECAST_AVAILABLE", "horizons": {"6h": {}}}}}
    waiting = {"symbols": {"EURUSD": {"state": "WAIT", "horizons": {}}}}
    ai = {"symbols": {"GBPUSD": {
        "bars_used": 192,
        "horizon_readiness": {"30m": {"timeframe": "M15", "ready": True}},
        "horizons": {"30m": {"state": "SILENCE"}},
    }}}
    ai_without_horizon_readiness = {"symbols": {"GBPUSD": {
        "bars_used": 900, "horizons": {"30m": {"state": "SILENCE"}}
    }}}
    assert api_server._forecast_result_valid("statistical", statistical)
    assert not api_server._forecast_result_valid("statistical", waiting)
    assert api_server._forecast_result_valid("predictive_ai", ai)
    assert not api_server._forecast_result_valid("predictive_ai", ai_without_horizon_readiness)
    assert not api_server._forecast_result_valid("predictive_ai", waiting)


def test_forecast_endpoint_returns_cached_result_without_running_model(monkeypatch):
    monkeypatch.setattr(api_server, "_schedule_forecast_refresh", lambda: None)
    payload = {"engine": "test", "state": "AVAILABLE", "symbols": {},
               "execution_enabled": False, "generated_at_ms": 123}
    with api_server._FORECAST_CACHE_LOCK:
        slot = api_server._FORECAST_CACHE["statistical"]
        old = dict(slot)
        slot.update({"data": payload, "signature": api_server._forecast_signature(None),
                     "generated_at_ms": 123, "running": False, "state": "READY"})
    try:
        result = api_server._forecast_api_payload("statistical")
        assert result["generated_at_ms"] == 123
        assert result["cache_state"] == "READY"
        assert result["execution_enabled"] is False
    finally:
        with api_server._FORECAST_CACHE_LOCK:
            api_server._FORECAST_CACHE["statistical"].clear()
            api_server._FORECAST_CACHE["statistical"].update(old)


def _forecast_test_snapshot():
    return {
        "bars": {
            "EURUSD": {
                "M15": [{"ts": 1000, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.1}],
                "H1": [{"ts": 2000, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.1}],
                "H4": [{"ts": 3000, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.1}],
                "D1": [{"ts": 4000, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.1}],
            },
            "GBPUSD": {"M15": [], "H1": [], "H4": [], "D1": []},
        },
        "dxy": {"status": "valid", "trend": "SELL", "value": 104.2,
                "timeframe": "D1", "ts": 5000, "source": "test"},
        "news": {"status": "clear", "source": "test", "checked_at": 6000,
                 "coverage_complete": True, "truncated": False,
                 "coverage_start_ms": 1000, "coverage_end_ms": 10000,
                 "events": [{"currency": "USD", "impact": "high", "event_at_ms": 7000,
                             "provider_event_id": "cpi", "name": "CPI",
                             "actual": 3.1, "forecast": 3.0, "previous": 2.9,
                             "status": "released"}]},
    }


def test_forecast_signature_tracks_native_timeframes_and_macro_context():
    snapshot = _forecast_test_snapshot()
    baseline = api_server._forecast_signature(snapshot)
    snapshot["bars"]["EURUSD"]["H4"][-1]["ts"] += 14_400_000
    assert api_server._forecast_signature(snapshot) != baseline

    snapshot = _forecast_test_snapshot()
    baseline = api_server._forecast_signature(snapshot)
    snapshot["dxy"]["trend"] = "BUY"
    assert api_server._forecast_signature(snapshot) != baseline

    snapshot = _forecast_test_snapshot()
    baseline = api_server._forecast_signature(snapshot)
    snapshot["news"]["events"][0]["actual"] = 2.7
    assert api_server._forecast_signature(snapshot) != baseline
