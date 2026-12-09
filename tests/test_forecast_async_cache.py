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
